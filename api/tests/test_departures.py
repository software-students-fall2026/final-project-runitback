"""Exercise departure and deletion rules on controlled records and transaction failures."""

from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from bson import ObjectId
from pymongo.errors import ConnectionFailure, DuplicateKeyError, OperationFailure

from api.app import create_app

OWNER, BEA, CAM, OUTSIDER, GROUP = (ObjectId() for _ in range(5))


def bill(payer, *people):
    """One $10 share for each person."""
    return {
        "group_id": GROUP,
        "payer_id": payer,
        "amount_cents": 1000 * len(people),
        "allocations": [{"user_id": who, "amount_cents": 1000} for who in people],
    }


def payment(payer, recipient, status):
    """One $10 repayment."""
    when = ObjectId().generation_time
    return {
        "_id": ObjectId(),
        "group_id": GROUP,
        "payer_id": payer,
        "recipient_id": recipient,
        "amount_cents": 1000,
        "status": status,
        "created_at": when,
        "confirmed_at": when if status == "confirmed" else None,
        "actor_id": payer,
        "request_key": str(uuid4()),
    }


@pytest.fixture(name="database")
def database_fixture():
    """A group of three with no bills."""
    database = MagicMock()
    group = {"_id": GROUP, "owner_id": OWNER, "member_ids": [OWNER, BEA, CAM]}
    group["ledger_version"] = 4
    database.groups.find_one.side_effect = lambda query, session: (
        group if query.get("member_ids", OWNER) in group["member_ids"] else None
    )
    database.expenses.find.return_value = []
    database.repayments.find.return_value = []
    # An exception inside a transaction must reach the caller.
    session = database.client.start_session.return_value.__enter__.return_value
    for context in (
        database.client.start_session.return_value,
        session.start_transaction.return_value,
    ):
        context.__exit__.return_value = False
    return database


def remove(database, actor, target, group=GROUP):
    """Send the request through the real app as a chosen signed-in user."""
    with patch("api.app.MongoClient"), patch(
        "api.app.require_session", lambda: actor
    ), patch("api.departures.sleep"):
        app = create_app()
        app.extensions["mongo"] = database
        reply = app.test_client().delete(f"/api/groups/{group}/members/{target}")
    return reply.status_code, (reply.get_json(silent=True) or {}).get("error")


def test_owner_removes_member(database):
    """Issue a new code so that the old one no longer works."""
    with patch("api.departures.new_code", return_value="B" * 10):
        assert remove(database, OWNER, BEA) == (204, None)
    call = database.groups.update_one.call_args
    session = database.client.start_session.return_value.__enter__.return_value
    assert call.args == (
        {"_id": GROUP},
        {
            "$pull": {"member_ids": BEA},
            "$inc": {"ledger_version": 1},
            "$set": {"invite_code": "B" * 10},
        },
    )
    assert call.kwargs == {"session": session}
    assert database.expenses.find.call_args.kwargs["session"] is session


def test_member_leaves(database):
    """Leaving keeps the code, so friends can still use it."""
    assert remove(database, BEA, BEA) == (204, None)
    changes = database.groups.update_one.call_args.args[1]
    assert changes == {"$pull": {"member_ids": BEA}, "$inc": {"ledger_version": 1}}


@pytest.mark.parametrize(
    "actor,target,expected",
    [
        (BEA, CAM, (403, "forbidden")),
        (BEA, OWNER, (403, "forbidden")),
        (OUTSIDER, BEA, (403, "forbidden")),
        (OUTSIDER, OUTSIDER, (403, "forbidden")),
        (OWNER, OWNER, (409, "owner_cannot_leave")),
        (OWNER, OUTSIDER, (404, "not_member")),
        (OWNER, "invalid", (404, "not_found")),
    ],
)
def test_permissions(database, actor, target, expected):
    """Only the owner removes others, and the group always keeps its owner."""
    assert remove(database, actor, target) == expected
    database.groups.update_one.assert_not_called()


@pytest.mark.parametrize("actor", [OWNER, BEA])
def test_must_be_settled(database, actor):
    """Debt, credit and pending payments block leaving and removal alike."""
    for payer in (OWNER, BEA):
        database.expenses.find.return_value = [bill(payer, OWNER, BEA)]
        assert remove(database, actor, BEA) == (409, "unsettled_balance")
    database.expenses.find.return_value = [bill(OWNER, OWNER, BEA)]
    database.repayments.find.return_value = [payment(BEA, OWNER, "pending")]
    assert remove(database, actor, BEA) == (409, "pending_repayment")
    database.groups.update_one.assert_not_called()
    database.repayments.find.return_value = [payment(BEA, OWNER, "confirmed")]
    assert remove(database, actor, BEA) == (204, None)


def test_other_debts_do_not_block(database):
    """Only the departing person's own balance matters."""
    database.expenses.find.return_value = [bill(OWNER, OWNER, CAM)]
    assert remove(database, BEA, BEA) == (204, None)


def test_conflicts_retry_with_fresh_checks(database):
    """A bill saved during the first attempt blocks the second."""

    def lose_race(*_args, **_kwargs):
        database.expenses.find.return_value = [bill(OWNER, OWNER, BEA)]
        raise OperationFailure("conflict", 112)

    database.groups.update_one.side_effect = lose_race
    assert remove(database, OWNER, BEA) == (409, "unsettled_balance")
    assert database.groups.update_one.call_count == 1


def test_repeated_conflicts_and_used_code(database):
    """Draw another code after a collision, and stop after five attempts."""
    database.groups.update_one.side_effect = [DuplicateKeyError("used", 11000), None]
    assert remove(database, OWNER, BEA) == (204, None)
    codes = [
        call.args[1]["$set"]["invite_code"]
        for call in database.groups.update_one.call_args_list
    ]
    assert len(set(codes)) == 2
    database.groups.update_one.reset_mock()
    database.groups.update_one.side_effect = OperationFailure("conflict", 112)
    assert remove(database, OWNER, BEA) == (409, "group_conflict")
    assert database.groups.update_one.call_count == 5


def test_uncertain_outcomes(database):
    """Never repeat a write that may have been saved, or ignore bad records."""
    unknown = ConnectionFailure("internal", ["UnknownTransactionCommitResult"])
    database.groups.update_one.side_effect = unknown
    assert remove(database, OWNER, BEA) == (503, "service_unavailable")
    assert database.groups.update_one.call_count == 1
    database.expenses.find.return_value = [{"group_id": GROUP}]
    assert remove(database, OWNER, BEA) == (503, "service_unavailable")
    assert database.groups.update_one.call_count == 1


def delete(database, actor, group=GROUP):
    """Ask the real app to delete the group as a chosen signed-in user."""
    with patch("api.app.MongoClient"), patch(
        "api.app.require_session", lambda: actor
    ), patch("api.departures.sleep"):
        app = create_app()
        app.extensions["mongo"] = database
        reply = app.test_client().delete(f"/api/groups/{group}")
    return reply.status_code, (reply.get_json(silent=True) or {}).get("error")


def assert_kept(database):
    """Nothing at all was deleted."""
    for name in ("groups", "expenses", "repayments"):
        getattr(database, name).delete_one.assert_not_called()
        getattr(database, name).delete_many.assert_not_called()


def test_owner_deletes_settled_group(database):
    """The group's bills and payments go with it in the same transaction."""
    database.expenses.find.return_value = [bill(OWNER, OWNER, BEA)]
    database.repayments.find.return_value = [payment(BEA, OWNER, "confirmed")]
    assert delete(database, OWNER) == (204, None)
    session = database.client.start_session.return_value.__enter__.return_value
    for name in ("expenses", "repayments"):
        getattr(database, name).delete_many.assert_called_once_with(
            {"group_id": GROUP}, session=session
        )
    database.groups.delete_one.assert_called_once_with({"_id": GROUP}, session=session)


@pytest.mark.parametrize(
    "actor,group,expected",
    [
        (BEA, GROUP, (403, "forbidden")),
        (OUTSIDER, GROUP, (403, "forbidden")),
        (OWNER, "invalid", (404, "not_found")),
    ],
)
def test_only_owner_deletes(database, actor, group, expected):
    """Members and outsiders cannot delete a group."""
    assert delete(database, actor, group) == expected
    assert_kept(database)


def test_delete_needs_everyone_settled(database):
    """Debts between other members count too, unlike when one person leaves."""
    database.expenses.find.return_value = [bill(BEA, BEA, CAM)]
    assert delete(database, OWNER) == (409, "unsettled_balance")
    database.repayments.find.return_value = [payment(CAM, BEA, "pending")]
    assert delete(database, OWNER) == (409, "pending_repayment")
    assert_kept(database)


def test_delete_conflict_rechecks_balances(database):
    """A bill saved during the first attempt stops the second."""

    def lose_race(*_args, **_kwargs):
        database.expenses.find.return_value = [bill(OWNER, OWNER, BEA)]
        raise OperationFailure("conflict", 112)

    database.groups.delete_one.side_effect = lose_race
    assert delete(database, OWNER) == (409, "unsettled_balance")
    assert database.groups.delete_one.call_count == 1
