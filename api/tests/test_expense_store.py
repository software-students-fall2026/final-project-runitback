"""Verify expense database operations without a running server."""

import json
from pathlib import Path

from unittest.mock import Mock

import pytest
from bson import BSON, ObjectId
from pymongo.errors import NetworkTimeout

from api.app import create_app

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


def test_create():
    """A single insert contains both inputs and allocations."""
    collection = Mock()
    collection.insert_one.return_value.inserted_id = ObjectId()
    doc = store.create_expense(collection, GROUP, A, REQUEST)
    collection.insert_one.assert_called_once_with(doc)
    assert doc["_id"] == collection.insert_one.return_value.inserted_id
    assert sum(row["amount_cents"] for row in doc["allocations"]) == 1000


def test_uncertain_insert():
    """Neither an unacknowledged result nor a lost reply permits a retry."""
    collection = Mock()
    collection.insert_one.return_value.acknowledged = False
    with pytest.raises(store.ExpenseWriteError, match="expense_reload_required"):
        store.create_expense(collection, GROUP, A, REQUEST)
    collection.insert_one.assert_called_once()


def test_timeout_response():
    """Test the Flask error mapping with a test-only endpoint."""
    app = create_app()
    collection = Mock()
    collection.insert_one.side_effect = NetworkTimeout("internal details")

    @app.post("/test-insert")
    def insert():
        return store.create_expense(collection, GROUP, A, REQUEST)

    response = app.test_client().post("/test-insert")
    assert response.status_code == 503
    assert response.json == {"error": "expense_reload_required"}
    collection.insert_one.assert_called_once()
    app.extensions["mongo"].client.close()


def test_group_history():
    """Use the group alone as the filter and a stable order on the same day."""
    collection = Mock()
    cursor = collection.find.return_value
    cursor.sort.return_value = [saved_dinner()]
    rows = list(store.list_expenses(collection, GROUP))
    collection.find.assert_called_once_with({"group_id": ObjectId(GROUP)})
    cursor.sort.assert_called_once_with([("expense_date", -1), ("_id", -1)])
    assert serialize_expense(rows[0])["allocations"] == DINNER["expense"]["allocations"]
