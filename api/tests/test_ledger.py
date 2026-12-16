"""Guard the expense transaction boundary and the read-only group API."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest
from bson import ObjectId
from pymongo.errors import OperationFailure

from api.app import create_app
from api.expense_store import ExpenseWriteError
from api.ledger import check_reservations, expense_transaction
from api.repayment_store import MongoRepaymentStore
from api.seed_group import seed_group

ACTOR, OTHER, GROUP = (ObjectId() for _ in range(3))


def snapshot(payer, credit):
    """Two pending transfers reserve the same payer and recipient."""
    pending = {
        "payer_id": "a",
        "recipient_id": "b",
        "status": "pending",
        "amount_cents": 500,
    }
    return SimpleNamespace(
        repayments={"1": pending, "2": pending, "3": dict(pending, status="confirmed")},
        balances=lambda: [
            {"user_id": "a", "balance_cents": payer},
            {"user_id": "b", "balance_cents": credit},
        ],
    )


@pytest.mark.parametrize("debt,credit", [(-999, 1000), (-1000, 999), (0, 0)])
def test_reservations(debt, credit):
    """A change must preserve enough credit and enough debt independently."""
    with pytest.raises(ExpenseWriteError, match="pending_repayment"):
        check_reservations(snapshot(debt, credit))


def test_expenses_use_one_session():
    """Every mutation uses the session checking membership and reservations."""
    db = Mock()
    session = Mock()
    db.client.start_session.return_value = nullcontext(session)
    session.start_transaction.return_value = nullcontext()
    db.groups.update_one.return_value.matched_count = 1
    with patch.object(
        MongoRepaymentStore, "read_in_session", return_value=snapshot(-1000, 1000)
    ) as read:
        with expense_transaction(db, GROUP, {ACTOR}) as bills:
            for name in ["insert_one", "update_one", "delete_one", "replace_one"]:
                getattr(bills, name)({})
                getattr(db.expenses, name).assert_called_once_with({}, session=session)
        read.assert_called_once_with(str(GROUP), session)
    change = db.groups.update_one.call_args
    assert change.args[0]["member_ids"] == {"$all": [ACTOR], "$size": 1}
    assert change.args[1] == {"$inc": {"ledger_version": 1}}
    assert change.kwargs["session"] is session
    db.groups.update_one.return_value.matched_count = 0
    with pytest.raises(ExpenseWriteError, match="expense_conflict"):
        with expense_transaction(db, GROUP, {ACTOR}):
            pass


@pytest.fixture(name="group_client")
def group_client_fixture(monkeypatch):
    """Use the app factory with a verified actor and controlled group records."""
    for module in ("api.app", "api.group_access"):
        monkeypatch.setattr(f"{module}.require_session", lambda: ACTOR)
    with patch("api.app.MongoClient"):
        app = create_app()
    return app.test_client(), app.extensions["mongo"]


def test_invalid_ledger_rejects_expense(group_client):
    """Reject the mutation without exposing unusable stored payment data."""
    client, db = group_client
    db.groups.find_one.return_value = {"_id": GROUP, "member_ids": [ACTOR]}
    session = Mock()
    db.client.start_session.return_value = nullcontext(session)
    session.start_transaction.return_value = nullcontext()
    db.groups.update_one.return_value.matched_count = 1
    with patch.object(
        MongoRepaymentStore, "read_in_session", side_effect=OSError("invalid_ledger")
    ):
        result = client.post(
            f"/api/groups/{GROUP}/expenses",
            json={
                "amount_cents": 100,
                "description": "Cab",
                "expense_date": "2026-12-16",
                "payer_id": str(ACTOR),
                "participant_ids": [str(ACTOR)],
                "split_type": "equal",
            },
        )
    assert result.status_code == 503 and result.json == {"error": "service_unavailable"}


def test_groups_scoped_to_member(group_client):
    """The API exposes public group fields and limits lookup to the caller."""
    client, db = group_client
    path = f"/api/groups/{GROUP}"
    db.groups.find_one.return_value = None
    assert client.get(path).status_code == 403
    assert client.get("/api/groups/invalid").status_code == 404
    db.groups.find_one.return_value = {
        "_id": GROUP,
        "name": "Dinner",
        "owner_id": ACTOR,
        "member_ids": [ACTOR],
        "invite_code": "test-only",
    }
    db.users.find.return_value = [{"_id": ACTOR, "username": "theo"}]
    response = client.get(path)
    assert response.json["names"] == {str(ACTOR): "theo"}
    assert "invite_code" not in response.json
    assert db.groups.find_one.call_args.args[0] == {"_id": GROUP, "member_ids": ACTOR}


def test_seed_requires_existing_accounts(group_client):
    """Creating the test group cannot fabricate identities."""
    client, db = group_client
    db.users.find.return_value = []
    for names in [[], ["one", "one", "two"], ["one", "two", "three"]]:
        with pytest.raises(ValueError):
            seed_group(db, names)
    db.groups.find_one_and_update.assert_not_called()
    db.users.find.return_value = [
        {"_id": uid, "username": name}
        for uid, name in zip(
            [ACTOR, OTHER, ObjectId()], ["one", "two", "three"], strict=True
        )
    ]
    db.groups.find_one_and_update.return_value = {"_id": GROUP}
    assert seed_group(db, ["one", "two", "three"]) == str(GROUP)
    # A seeded group's invite must work on the same join route as any other.
    saved = db.groups.find_one_and_update.call_args.args[1]["$setOnInsert"]
    db.__getitem__.return_value = db.groups
    db.groups.find_one_and_update.return_value = None
    db.groups.find_one.return_value = None
    joined = client.post("/api/groups/join", json={"invite_code": saved["invite_code"]})
    assert (joined.status_code, joined.json) == (404, {"error": "invite_not_found"})
    assert db.groups.find_one.call_args.args[0]["invite_code"] == saved["invite_code"]


@pytest.mark.parametrize("unknown", [True, False])
def test_transaction_conflict_requires_known_outcome(unknown):
    """An uncertain commit must never be reported as a definite rejection."""
    db = MagicMock()
    labels = ["UnknownTransactionCommitResult"] if unknown else []
    session = db.client.start_session.return_value.__enter__.return_value
    transaction = session.start_transaction.return_value
    transaction.__exit__.side_effect = OperationFailure(
        "write conflict", 112, {"errorLabels": labels}
    )
    db.groups.update_one.return_value.matched_count = 1
    expected = OperationFailure if unknown else ExpenseWriteError
    with patch.object(
        MongoRepaymentStore, "read_in_session", return_value=snapshot(-1000, 1000)
    ), pytest.raises(expected) as failure:
        with expense_transaction(db, GROUP, {ACTOR}):
            pass
    if not unknown:
        assert failure.value.status == 409
