"""Persistence for expenses after the caller has checked group access."""

from datetime import datetime, timezone
import re

from bson import ObjectId
from pymongo.errors import DuplicateKeyError, OperationFailure, PyMongoError

from api.expenses import (
    REQUIRED_EXPENSE_FIELDS,
    serialize_expense,
    validate_expense_request,
)

SUBMISSION_INDEX = {"group_id": 1, "creator_id": 1, "submission_key": 1}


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
        if (
            isinstance(exc, OperationFailure)
            and exc.code == 112
            and not exc.has_error_label("UnknownTransactionCommitResult")
        ):
            raise ExpenseWriteError("expense_conflict", 409) from exc
        if (
            isinstance(exc, DuplicateKeyError)
            and (exc.details or {}).get("keyPattern") == SUBMISSION_INDEX
        ):
            raise ExpenseWriteError("submission_key_reused", 409) from exc
        raise ExpenseWriteError("expense_reload_required", 503) from exc
    if not result.acknowledged:
        raise ExpenseWriteError("expense_reload_required", 503)
    return result


def create_expense(collection, group_id, creator_id, data, key=None):
    """Insert the complete bill once and return its saved fields."""
    doc = prepare_expense(group_id, creator_id, data)
    if key is not None:
        if not re.fullmatch("[0-9a-f]{32}", key):
            raise ValueError("invalid_submission_key")
        # Ensure uniqueness before the first keyed insert, even with concurrent workers.
        collection.create_index(
            list(SUBMISSION_INDEX.items()),
            unique=True,
            partialFilterExpression={"submission_key": {"$exists": True}},
        )
        doc["submission_key"] = key
    result = _write_once(collection.insert_one, doc)
    doc["_id"] = result.inserted_id
    return doc


def active_expense_query(group_id):
    """Use for history, balances and insights, including bills predating Undo."""
    return {"group_id": ObjectId(group_id), "deleted": {"$ne": True}}


def list_expenses(collection, group_id, *, session=None):
    """Read the entire group history, including people who have since left."""
    return collection.find(active_expense_query(group_id), session=session).sort(
        [("expense_date", -1), ("_id", -1)]
    )


def _write_filter(current, actor_id, expected_version):
    """Check the caller's copy and repeat the conditions in the database write."""
    if (
        not isinstance(expected_version, int)
        or isinstance(expected_version, bool)
        or expected_version < 1
    ):
        raise ExpenseWriteError("invalid_version", 400)
    if current["creator_id"] != ObjectId(actor_id):
        raise ExpenseWriteError("forbidden", 403)
    if current["version"] != expected_version:
        raise ExpenseWriteError("expense_conflict", 409)
    return {
        "_id": current["_id"],
        "group_id": current["group_id"],
        "creator_id": current["creator_id"],
        "version": expected_version,
    }


def _edit_fields(current, changes):
    """Merge a partial edit with the saved inputs, never with client allocations."""
    if not isinstance(changes, dict) or not changes:
        raise ValueError("invalid_expense_fields")
    public = serialize_expense(current)
    inputs = {key: public[key] for key in REQUIRED_EXPENSE_FIELDS}
    if (
        "split_values" in public
        and changes.get("split_type", public["split_type"]) == public["split_type"]
    ):
        inputs["split_values"] = public["split_values"]
    merged = {**inputs, **changes}
    fields = _stored_fields(merged)
    if (
        merged["amount_cents"] == public["amount_cents"]
        and sorted(merged["participant_ids"]) == sorted(public["participant_ids"])
        and merged["split_type"] == public["split_type"]
        and merged.get("split_values") == public.get("split_values")
    ):
        fields["allocations"] = [row.copy() for row in current["allocations"]]
    return fields


def edit_expense(collection, current, actor_id, expected_version, changes):
    """Store a validated edit and its allocations in one conditional update."""
    query = _write_filter(current, actor_id, expected_version)
    fields = _edit_fields(current, changes)
    fields["version"] = expected_version + 1
    fields["updated_at"] = datetime.now(timezone.utc)
    update = {"$set": fields}
    if "split_values" in current and "split_values" not in fields:
        update["$unset"] = {"split_values": ""}
    result = _write_once(collection.update_one, query, update)
    if result.matched_count == 0:
        raise ExpenseWriteError("expense_conflict", 409)
    return {**query, "created_at": current["created_at"], **fields}


def delete_expense(collection, current, actor_id, expected_version):
    """An older page cannot delete a bill that has since changed."""
    query = _write_filter(current, actor_id, expected_version)
    if "submission_key" in current:
        # Replacing in one write keeps the unique key reserved throughout Undo.
        marker = {field: current[field] for field in SUBMISSION_INDEX}
        marker["deleted"] = True
        removed = _write_once(collection.replace_one, query, marker).matched_count
    else:
        # Unkeyed bills have no submission to protect against replay.
        removed = _write_once(collection.delete_one, query).deleted_count
    if not removed:
        raise ExpenseWriteError("expense_conflict", 409)
