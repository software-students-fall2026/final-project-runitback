"""Check the ledger transaction boundary with PyMongo doubles and local BSON."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from bson import BSON, ObjectId
from pymongo.errors import NetworkTimeout, OperationFailure

from api.repayment_store import MongoRepaymentStore
from api.repayments import Repayments

BRIAN, THEO, GROUP, PAYMENT = [ObjectId(f"{i:024x}") for i in (1, 3, 4, 6)]
GID, PID = str(GROUP), str(PAYMENT)
KEY = str(uuid4())
REQUEST = (str(THEO), KEY)
BODY = {"payer_id": str(THEO), "recipient_id": str(BRIAN), "amount_cents": 1000}
PENDING = dict(
    BODY,
    id=PID,
    group_id=GID,
    status="pending",
    created_at="2026-12-16T01:00:00.123Z",
    confirmed_at=None,
)
CONFIRMED = dict(PENDING, status="confirmed", confirmed_at="2026-12-16T02:00:00.456Z")
STORED = {
    "_id": PAYMENT,
    "group_id": GROUP,
    "payer_id": THEO,
    "recipient_id": BRIAN,
    "amount_cents": 1000,
    "status": "pending",
    "actor_id": THEO,
    "request_key": KEY,
    "created_at": datetime(2026, 12, 16, 1, 0, 0, 123000, tzinfo=timezone.utc),
    "confirmed_at": None,
}


@pytest.fixture(name="db")
def mock_database():
    """A $45 expense with saved unequal shares leaves Theo owing $30."""
    database = MagicMock()
    database.groups.find_one.return_value = {"_id": GROUP, "member_ids": [THEO, BRIAN]}
    database.expenses.find.return_value = [
        {
            "group_id": GROUP,
            "payer_id": BRIAN,
            "amount_cents": 4500,
            "allocations": [
                {"user_id": THEO, "amount_cents": 3000},
                {"user_id": BRIAN, "amount_cents": 1500},
            ],
        }
    ]
    database.repayments.find.return_value = []
    for collection in (database.groups, database.repayments):
        collection.update_one.return_value = Mock(acknowledged=True, matched_count=1)
    database.repayments.insert_one.return_value = Mock(acknowledged=True)
    return database


def test_read_snapshot(db):
    """Every query uses the same transaction. Only active bills count."""
    db.repayments.find.return_value = [STORED]
    snapshot = MongoRepaymentStore(db).read(GID)
    session = db.client.start_session.return_value.__enter__.return_value
    options = session.start_transaction.call_args.kwargs
    assert options["read_concern"].level == "snapshot"
    assert options["write_concern"].document == {"w": "majority"}
    db.groups.find_one.assert_called_once_with({"_id": GROUP}, session=session)
    db.expenses.find.assert_called_once_with(
        {"group_id": GROUP, "deleted": {"$ne": True}}, session=session
    )
    db.repayments.find.assert_called_once_with({"group_id": GROUP}, session=session)
    assert snapshot.version == 0 and snapshot.member_ids == {str(THEO), str(BRIAN)}
    assert snapshot.repayments == {PID: PENDING} and snapshot.requests == {REQUEST: PID}
    assert [row["balance_cents"] for row in snapshot.balances()] == [3000, -3000]
    assert snapshot.available_cents(str(THEO), str(BRIAN)) == 2000


def test_existing_session(db):
    """An expense writer retains control of its transaction."""
    session = Mock()
    db.groups.find_one.return_value["ledger_version"] = 7
    snapshot = MongoRepaymentStore(db).read_in_session(GID, session)
    assert snapshot.version == 7
    for query in (db.groups.find_one, db.expenses.find, db.repayments.find):
        assert query.call_args.kwargs["session"] is session
    db.client.start_session.assert_not_called()
    assert not session.mock_calls


def test_lookup_and_absent_group(db):
    """Resolve the saved group alone and distinguish missing documents."""
    store = MongoRepaymentStore(db)
    db.repayments.find_one.return_value = {"group_id": GROUP}
    assert store.group_id_for(PID) == GID
    db.repayments.find_one.assert_called_once_with({"_id": PAYMENT}, {"group_id": 1})
    db.repayments.find_one.return_value = None
    assert store.group_id_for(PID) is None
    db.groups.find_one.return_value = None
    assert store.read(GID) is None
    db.expenses.find.assert_not_called()
    db.repayments.find.assert_not_called()


def test_invalid_lookup(db):
    """Malformed references cannot produce a usable group ID."""
    store = MongoRepaymentStore(db)
    assert store.group_id_for("bad") is None
    db.repayments.find_one.assert_not_called()
    db.repayments.find_one.return_value = {"group_id": GID}
    with pytest.raises(OSError):
        store.group_id_for(PID)
    with pytest.raises(OSError):
        store.read_in_session(GID, None)


@pytest.mark.parametrize("direct", [False, True])
def test_insert_and_replay(db, direct):
    """The private key and payment survive one BSON round trip in the same document."""
    store = MongoRepaymentStore(db)
    snapshot = store.read_in_session(GID, Mock())
    actor = BRIAN if direct else THEO
    payment = dict(PENDING, created_at="2026-12-16T01:00:00.123987Z")
    expected = STORED.copy()
    if direct:
        payment.update(status="confirmed", confirmed_at=payment["created_at"])
        expected.update(
            status="confirmed", confirmed_at=STORED["created_at"], actor_id=BRIAN
        )
    assert store.save_if_current(snapshot, payment, (str(actor), KEY)) is True
    session = db.client.start_session.return_value.__enter__.return_value
    db.groups.update_one.assert_called_once_with(
        {
            "_id": GROUP,
            "member_ids": {"$all": [BRIAN, THEO], "$size": 2},
            "$or": [{"ledger_version": 0}, {"ledger_version": {"$exists": False}}],
        },
        {"$inc": {"ledger_version": 1}},
        session=session,
    )
    db.repayments.insert_one.assert_called_once_with(expected, session=session)
    session.start_transaction.return_value.__exit__.assert_called_once_with(
        None, None, None
    )
    db.repayments.find.return_value = [BSON.encode(expected).decode()]
    db.groups.find_one.return_value["ledger_version"] = 1
    saved = PENDING.copy()
    if direct:
        saved.update(status="confirmed", confirmed_at=saved["created_at"])
    assert Repayments(store, GID, str(actor)).create(BODY, KEY) == (saved, 200)
    db.repayments.insert_one.assert_called_once()


def test_confirm_once(db):
    """Match the pending row and change only confirmation fields, preserving the key."""
    db.groups.find_one.return_value["ledger_version"] = 9
    db.repayments.find.return_value = [STORED]
    store = MongoRepaymentStore(db)
    snapshot = store.read_in_session(GID, Mock())
    assert store.save_if_current(snapshot, CONFIRMED, None) is True
    session = db.client.start_session.return_value.__enter__.return_value
    assert db.groups.update_one.call_args.args[0]["ledger_version"] == 9
    assert db.groups.update_one.call_args.kwargs["session"] is session
    match = {k: v for k, v in STORED.items() if k not in ("request_key", "actor_id")}
    changes = {
        "status": "confirmed",
        "confirmed_at": datetime.fromisoformat(CONFIRMED["confirmed_at"]),
    }
    db.repayments.update_one.assert_called_once_with(
        match, {"$set": changes}, upsert=False, session=session
    )
    db.repayments.find.return_value = [BSON.encode({**STORED, **changes}).decode()]
    assert Repayments(store, GID, str(BRIAN)).confirm(PID) == (CONFIRMED, 200)
    assert Repayments(store, GID, str(THEO)).create(BODY, KEY) == (CONFIRMED, 200)
    db.repayments.update_one.assert_called_once()
    db.repayments.insert_one.assert_not_called()


@pytest.mark.parametrize("collection", ["groups", "repayments"])
def test_stale_match_aborts_transaction(db, collection):
    """Even a miss on the second update must roll back the ledger increment."""
    db.repayments.find.return_value = [STORED]
    store = MongoRepaymentStore(db)
    snapshot = store.read_in_session(GID, Mock())
    getattr(db, collection).update_one.return_value.matched_count = 0
    assert store.save_if_current(snapshot, CONFIRMED, None) is False
    session = db.client.start_session.return_value.__enter__.return_value
    assert session.start_transaction.return_value.__exit__.call_args.args[0] is not None
    assert db.repayments.update_one.called == (collection == "repayments")
    db.repayments.insert_one.assert_not_called()


def test_reject_stale_inputs_before_write(db):
    """An existing key cannot create again or confirm a different amount."""
    db.repayments.find.return_value = [STORED]
    store = MongoRepaymentStore(db)
    snapshot = store.read_in_session(GID, Mock())
    assert (
        store.save_if_current(snapshot, dict(PENDING, id=str(ObjectId())), REQUEST)
        is False
    )
    assert (
        store.save_if_current(snapshot, dict(CONFIRMED, amount_cents=1), None) is False
    )
    db.client.start_session.assert_not_called()


@pytest.mark.parametrize(
    "payment,submission",
    [
        (dict(PENDING, amount_cents=True), REQUEST),
        (dict(PENDING, recipient_id=PID), REQUEST),
        (PENDING, (str(BRIAN), KEY)),
    ],
)
def test_invalid_write(db, payment, submission):
    """Reject malformed inputs before touching the version counter."""
    store = MongoRepaymentStore(db)
    snapshot = store.read_in_session(GID, Mock())
    with pytest.raises(OSError):
        store.save_if_current(snapshot, payment, submission)
    db.client.start_session.assert_not_called()


def test_unacknowledged_version(db):
    """An unacknowledged group change is not a known stale match."""
    store = MongoRepaymentStore(db)
    snapshot = store.read_in_session(GID, Mock())
    db.groups.update_one.return_value.acknowledged = False
    with pytest.raises(OSError):
        store.save_if_current(snapshot, PENDING, REQUEST)
    db.repayments.insert_one.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        OperationFailure("conflict", 112),
        OperationFailure(
            "aborted", 251, {"errorLabels": ["TransientTransactionError"]}
        ),
    ],
)
def test_aborted_conflict(db, error):
    """A definite transaction abort allows the service to read again."""
    store = MongoRepaymentStore(db)
    snapshot = store.read_in_session(GID, Mock())
    db.groups.update_one.side_effect = error
    assert store.save_if_current(snapshot, PENDING, REQUEST) is False
    db.groups.update_one.assert_called_once()
    db.repayments.insert_one.assert_not_called()


@pytest.mark.parametrize("failure", ["commit", "timeout", "unacknowledged"])
def test_no_replay_on_uncertain_write(db, failure):
    """An unknown commit outcome takes priority over any retryable label."""
    store = MongoRepaymentStore(db)
    if failure == "commit":
        session = db.client.start_session.return_value.__enter__.return_value
        error = OperationFailure(
            "unknown",
            112,
            {
                "errorLabels": [
                    "UnknownTransactionCommitResult",
                    "TransientTransactionError",
                ]
            },
        )
        session.start_transaction.return_value.__exit__.side_effect = [False, error]
    elif failure == "timeout":
        db.repayments.insert_one.side_effect = NetworkTimeout("lost reply")
    else:
        db.repayments.insert_one.return_value.acknowledged = False
    result = Repayments(store, GID, str(THEO)).create(BODY, KEY)
    assert result == ({"error": "unavailable"}, 503)
    db.groups.update_one.assert_called_once()
    db.repayments.insert_one.assert_called_once()


@pytest.mark.parametrize(
    "change",
    [
        {"actor_id": BRIAN},
        {"request_key": "invalid"},
        {"amount_cents": -1},
        {"recipient_id": str(BRIAN)},
        {"created_at": "invalid"},
        {"group_id": PAYMENT},
    ],
)
def test_invalid_payment(db, change):
    """Never reserve against a corrupt history or expose private fields."""
    db.repayments.find.return_value = [dict(STORED, **change)]
    result = Repayments(MongoRepaymentStore(db), GID, str(THEO)).create(BODY, KEY)
    assert result == ({"error": "unavailable"}, 503)
    db.groups.update_one.assert_not_called()


@pytest.mark.parametrize("corruption", ["members", "version", "split", "duplicate_key"])
def test_invalid_snapshot(db, corruption):
    """Reject broken group, expense or retry data inside a caller-owned transaction."""
    if corruption == "members":
        db.groups.find_one.return_value["member_ids"].append(THEO)
    elif corruption == "version":
        db.groups.find_one.return_value["ledger_version"] = True
    elif corruption == "split":
        db.expenses.find.return_value[0]["allocations"][0]["amount_cents"] = 1
    else:
        db.repayments.find.return_value = [STORED, dict(STORED, _id=ObjectId())]
    with pytest.raises(OSError):
        MongoRepaymentStore(db).read_in_session(GID, Mock())
