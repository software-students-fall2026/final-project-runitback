"""Persistence for expenses after the caller has checked group access."""

from datetime import datetime, timezone

from bson import ObjectId
from pymongo.errors import PyMongoError

from api.expenses import validate_expense_request


def _stored_fields(data):
    """Validate the input before converting references for MongoDB."""
    fields = validate_expense_request(data)
    fields["payer_id"] = ObjectId(fields["payer_id"])
    fields["participant_ids"] = [ObjectId(uid) for uid in fields["participant_ids"]]
    for row in fields["allocations"]:
        row["user_id"] = ObjectId(row["user_id"])
    return fields


def prepare_expense(group_id, creator_id, data):
    """Use identifiers from the group and session, never from the request body."""
    return {
        **_stored_fields(data),
        "group_id": ObjectId(group_id),
        "creator_id": ObjectId(creator_id),
        "created_at": datetime.now(timezone.utc),
        "version": 1,
    }


class ExpenseWriteError(Exception):
    """A failed expense write that needs a specific API response."""

    def __init__(self, code, status):
        super().__init__(code)
        self.status = status


def _write_once(operation, *args):
    """Never replay a write when the server may already have applied it."""
    try:
        result = operation(*args)
    except PyMongoError as exc:
        raise ExpenseWriteError("expense_reload_required", 503) from exc
    if not result.acknowledged:
        raise ExpenseWriteError("expense_reload_required", 503)
    return result


def create_expense(collection, group_id, creator_id, data):
    """Insert the complete bill once and return its saved fields."""
    doc = prepare_expense(group_id, creator_id, data)
    result = _write_once(collection.insert_one, doc)
    doc["_id"] = result.inserted_id
    return doc


def list_expenses(collection, group_id):
    """Read the entire group history, including people who have since left."""
    return collection.find({"group_id": ObjectId(group_id)}).sort(
        [("expense_date", -1), ("_id", -1)]
    )
