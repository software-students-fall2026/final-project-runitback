"""MongoDB adapter for the group ledger. All ledger writers must advance its version."""

from contextlib import contextmanager
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import BSONError
from pymongo.errors import OperationFailure, PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from api.repayments import GroupSnapshot, _valid_key, _valid_payment
from api.splits import is_user_id

DATA_ERRORS = (BSONError, KeyError, TypeError, ValueError, OverflowError)


class _Stale(Exception):
    """Leave the transaction with an exception to roll back the version increment."""


@contextmanager
def _transaction(database):
    """One attempt only. Do not let a callback replay a possibly committed write."""
    with database.client.start_session() as session:
        with session.start_transaction(
            read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority")
        ):
            yield session


def _public_id(value):
    if not isinstance(value, ObjectId):
        raise ValueError("invalid_stored_id")
    return str(value)


def _date(timestamp):
    if timestamp is None:
        return None
    value = datetime.fromisoformat(timestamp).astimezone(timezone.utc)
    return value.replace(microsecond=value.microsecond // 1000 * 1000)


def _timestamp(value):
    if not isinstance(value, datetime):
        raise ValueError("invalid_stored_time")
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _expense(doc):
    """Use the original saved allocations, including historical participants."""
    return {
        "group_id": _public_id(doc["group_id"]),
        "payer_id": _public_id(doc["payer_id"]),
        "amount_cents": doc["amount_cents"],
        "allocations": [
            {"user_id": _public_id(row["user_id"]), "amount_cents": row["amount_cents"]}
            for row in doc["allocations"]
        ],
    }


def _history(documents):
    payments, requests = {}, {}
    for doc in documents:
        payment_id = _public_id(doc["_id"])
        request = (_public_id(doc["actor_id"]), doc["request_key"])
        if request in requests or payment_id in payments:
            raise ValueError("duplicate_repayment")
        requests[request] = payment_id
        confirmed = doc["confirmed_at"]
        payments[payment_id] = {
            "id": payment_id,
            "group_id": _public_id(doc["group_id"]),
            "payer_id": _public_id(doc["payer_id"]),
            "recipient_id": _public_id(doc["recipient_id"]),
            "amount_cents": doc["amount_cents"],
            "status": doc["status"],
            "created_at": _timestamp(doc["created_at"]),
            "confirmed_at": None if confirmed is None else _timestamp(confirmed),
        }
    return payments, requests


def _version_filter(snapshot):
    members = [ObjectId(uid) for uid in sorted(snapshot.member_ids)]
    query = {
        "_id": ObjectId(snapshot.group_id),
        "member_ids": {"$all": members, "$size": len(members)},
    }
    if snapshot.version == 0:
        query["$or"] = [{"ledger_version": 0}, {"ledger_version": {"$exists": False}}]
    else:
        query["ledger_version"] = snapshot.version
    return query


def _document(snapshot, payment, request):
    """Prepare an insert or the exact pending document to match on confirmation."""
    if not isinstance(snapshot, GroupSnapshot):
        raise ValueError("invalid_snapshot")
    snapshot.balances()  # Reject corrupt reservations before building a write filter.
    pid = payment["id"]
    if not _valid_payment(snapshot.group_id, pid, payment):
        raise ValueError("invalid_payment")
    if not {payment["payer_id"], payment["recipient_id"]} <= snapshot.member_ids:
        raise ValueError("invalid_membership")
    doc = {
        "_id": ObjectId(pid),
        "group_id": ObjectId(snapshot.group_id),
        "payer_id": ObjectId(payment["payer_id"]),
        "recipient_id": ObjectId(payment["recipient_id"]),
        "amount_cents": payment["amount_cents"],
        "created_at": _date(payment["created_at"]),
        "status": payment["status"],
        "confirmed_at": _date(payment["confirmed_at"]),
    }
    if request is None:
        pending = dict(payment, status="pending", confirmed_at=None)
        if payment["status"] != "confirmed" or snapshot.repayments.get(pid) != pending:
            raise _Stale
        return dict(doc, status="pending", confirmed_at=None)

    actor, key = request
    expected = (
        payment["payer_id"]
        if payment["status"] == "pending"
        else payment["recipient_id"]
    )
    if actor != expected or not _valid_key(key):
        raise ValueError("invalid_request")
    if pid in snapshot.repayments or request in snapshot.requests:
        raise _Stale
    return dict(doc, actor_id=ObjectId(actor), request_key=key)


def _matched(result):
    if result is None or result.acknowledged is not True:
        raise OSError("unacknowledged_write")
    if result.matched_count == 0:
        raise _Stale


class MongoRepaymentStore:
    """Require a transaction-capable MongoDB deployment and a shared group version."""

    def __init__(self, database):
        self.db = database

    def read(self, gid_str):
        """Read membership, active expenses and payments at one point in time."""
        with _transaction(self.db) as session:
            return self.read_in_session(gid_str, session)

    def read_in_session(self, gid_str, session):
        """Use the caller's transaction, including its own uncommitted expense edits."""
        if not is_user_id(gid_str) or session is None:
            raise OSError("invalid_snapshot_request")
        try:
            gid = ObjectId(gid_str)
            group = self.db.groups.find_one({"_id": gid}, session=session)
            if group is None:
                return None
            raw = group["member_ids"]
            members = {_public_id(uid) for uid in raw}
            if (
                group["_id"] != gid
                or not isinstance(raw, list)
                or len(members) != len(raw)
            ):
                raise ValueError("invalid_group")
            expenses = self.db.expenses.find(
                {"group_id": gid, "deleted": {"$ne": True}}, session=session
            )
            payments, requests = _history(
                self.db.repayments.find({"group_id": gid}, session=session)
            )
            snapshot = GroupSnapshot(
                gid_str,
                group.get("ledger_version", 0),
                members,
                [_expense(doc) for doc in expenses],
                payments,
                requests,
            )
            snapshot.balances()  # Validate financial records before exposing the snapshot.
            return snapshot
        except DATA_ERRORS as exc:
            raise OSError("invalid_ledger") from exc

    def group_id_for(self, payment_id_str):
        """Look up only the saved group before the caller checks access."""
        if not is_user_id(payment_id_str):
            return None
        try:
            doc = self.db.repayments.find_one(
                {"_id": ObjectId(payment_id_str)}, {"group_id": 1}
            )
            return None if doc is None else _public_id(doc["group_id"])
        except DATA_ERRORS as exc:
            raise OSError("invalid_repayment_group") from exc

    def save_if_current(self, snapshot, payment, request):
        """Return False only when the write is known not to have committed."""
        try:
            doc = _document(snapshot, payment, request)
            with _transaction(self.db) as session:
                _matched(
                    self.db.groups.update_one(
                        _version_filter(snapshot),
                        {"$inc": {"ledger_version": 1}},
                        session=session,
                    )
                )
                if request is None:
                    changes = {
                        "status": "confirmed",
                        "confirmed_at": _date(payment["confirmed_at"]),
                    }
                    _matched(
                        self.db.repayments.update_one(
                            doc, {"$set": changes}, upsert=False, session=session
                        )
                    )
                else:
                    result = self.db.repayments.insert_one(doc, session=session)
                    if result is None or result.acknowledged is not True:
                        raise OSError("unacknowledged_write")
        except _Stale:
            return False
        except PyMongoError as exc:
            write_conflict = isinstance(exc, OperationFailure) and exc.code == 112
            aborted = write_conflict or exc.has_error_label("TransientTransactionError")
            if aborted and not exc.has_error_label("UnknownTransactionCommitResult"):
                return False
            raise OSError("repayment_unavailable") from exc
        except DATA_ERRORS as exc:
            raise OSError("invalid_ledger") from exc
        return True
