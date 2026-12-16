"""Verify expense database operations without a running server."""

import json
from pathlib import Path

import pytest
from bson import BSON, ObjectId

from api import expense_store as store
from api.expenses import serialize_expense

DINNER = json.loads(
    (Path(__file__).resolve().parents[2] / "tests/dinner.json").read_text(
        encoding="utf-8"
    )
)
REQUEST = DINNER["expense_request"]
GROUP = DINNER["group"]["id"]
A, B, C = DINNER["group"]["member_ids"]


def saved_dinner():
    """Represent an expense read back from MongoDB."""
    doc = store.prepare_expense(GROUP, A, REQUEST)
    doc["_id"] = ObjectId(DINNER["expense"]["id"])
    return BSON.encode(doc).decode()


def test_new_document():
    """Version and creator come from the server. The payer can be different."""
    doc = store.prepare_expense(GROUP, B, REQUEST)
    assert doc["creator_id"] == ObjectId(B)
    assert doc["payer_id"] == ObjectId(A)
    assert doc["group_id"] == ObjectId(GROUP)
    assert doc["participant_ids"] == [ObjectId(C), ObjectId(B), ObjectId(A)]
    assert doc["allocations"][0]["user_id"] == ObjectId(A)
    assert doc["version"] == 1
    assert "updated_at" not in doc
    public = serialize_expense(saved_dinner())
    assert public.pop("created_at").endswith("Z")
    assert public == DINNER["expense"]
    with pytest.raises(ValueError, match="invalid_expense_fields"):
        store.prepare_expense(GROUP, B, dict(REQUEST, version=20))
