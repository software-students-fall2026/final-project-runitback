"""Persistence for expenses after the caller has checked group access."""

from datetime import datetime, timezone

from bson import ObjectId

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
