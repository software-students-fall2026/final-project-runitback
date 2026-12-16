"""Verify expense database operations without a running server."""

import json
from pathlib import Path

from unittest.mock import Mock

import pytest
from bson import BSON, ObjectId
from pymongo.errors import NetworkTimeout, OperationFailure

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
    """Exclude deleted bills and keep a stable order on the same day."""
    collection = Mock()
    cursor = collection.find.return_value
    cursor.sort.return_value = [saved_dinner()]
    rows = list(store.list_expenses(collection, GROUP, session="snapshot"))
    collection.find.assert_called_once_with(
        {"group_id": ObjectId(GROUP), "deleted": {"$ne": True}}, session="snapshot"
    )
    cursor.sort.assert_called_once_with([("expense_date", -1), ("_id", -1)])
    assert serialize_expense(rows[0])["allocations"] == DINNER["expense"]["allocations"]


def test_edit():
    """One conditional write saves the new total, shares and version together."""
    collection = Mock()
    original = saved_dinner()
    before = BSON.encode(original)
    edited = store.edit_expense(collection, original, A, 1, {"amount_cents": 1100})
    collection.update_one.assert_called_once()
    query, update = collection.update_one.call_args.args
    assert query == {
        key: original[key] for key in ("_id", "group_id", "creator_id", "version")
    }
    assert set(update) == {"$set"}
    assert not {"creator_id", "group_id", "created_at", "_id"} & update["$set"].keys()
    assert {**original, **update["$set"]} == edited
    assert edited["version"] == 2 and edited["amount_cents"] == 1100
    assert [r["amount_cents"] for r in edited["allocations"]] == [367, 367, 366]
    assert BSON.encode(original) == before


def test_two_edits_same_version():
    """Both requests saw version one. Only the first write matched."""
    collection = Mock()
    collection.update_one.side_effect = [Mock(matched_count=1), Mock(matched_count=0)]
    current = saved_dinner()
    app = create_app()

    @app.patch("/test-edit/<int:amount>")
    def edit(amount):
        doc = store.edit_expense(collection, current, A, 1, {"amount_cents": amount})
        return serialize_expense(doc)

    client = app.test_client()
    assert client.patch("/test-edit/1100").json["version"] == 2
    stale = client.patch("/test-edit/1200")
    assert stale.status_code == 409 and stale.json == {"error": "expense_conflict"}
    assert [
        call.args[0]["version"] for call in collection.update_one.call_args_list
    ] == [1, 1]
    app.extensions["mongo"].client.close()


@pytest.mark.parametrize(
    "actor,version,status",
    [
        (B, 1, 403),
        (A, 2, 409),
        (A, None, 400),
        (A, True, 400),
        (A, 0, 400),
        (A, 1.0, 400),
    ],
)
def test_invalid_edit(actor, version, status):
    """Check actor and version before issuing any write."""
    collection = Mock()
    with pytest.raises(store.ExpenseWriteError) as error:
        store.edit_expense(
            collection, saved_dinner(), actor, version, {"amount_cents": 1100}
        )
    assert error.value.status == status
    collection.update_one.assert_not_called()


@pytest.mark.parametrize(
    "changes",
    [{}, {"creator_id": B}, {"allocations": []}, {"version": 2}, {"amount_cents": 0}],
)
def test_bad_patch(changes):
    """Invalid edits cannot modify stored data."""
    collection = Mock()
    with pytest.raises(ValueError):
        store.edit_expense(collection, saved_dinner(), A, 1, changes)
    collection.update_one.assert_not_called()


def test_custom_to_equal():
    """Remove obsolete custom values in the same write."""
    collection = Mock()
    current = saved_dinner()
    current.update(split_type="shares", split_values={A: 1, B: 1, C: 1})
    edited = store.edit_expense(collection, current, A, 1, {"split_type": "equal"})
    assert "split_values" not in edited
    assert collection.update_one.call_args.args[1]["$unset"] == {"split_values": ""}


def test_historical_allocations():
    """A description change preserves even an earlier rounding decision."""
    collection = Mock()
    current = saved_dinner()
    current.update(split_type="shares", split_values={A: 1, B: 1, C: 1})
    current["allocations"][0]["amount_cents"] = 333
    current["allocations"][2]["amount_cents"] = 334
    edited = store.edit_expense(collection, current, A, 1, {"description": "Dinner"})
    assert [r["amount_cents"] for r in edited["allocations"]] == [333, 333, 334]
    assert edited["split_values"] == current["split_values"]


def test_lost_update_reply():
    """A timeout after recalculation requires a reload, without another write."""
    collection = Mock()
    collection.update_one.side_effect = NetworkTimeout("internal")
    current = saved_dinner()
    with pytest.raises(
        store.ExpenseWriteError, match="expense_reload_required"
    ) as error:
        store.edit_expense(collection, current, A, 1, {"amount_cents": 1100})
    assert error.value.status == 503
    collection.update_one.assert_called_once()
    assert current["version"] == 1 and current["amount_cents"] == 1000


def test_failed_recalculation_does_not_write():
    """An edit that breaks the exact total fails before contacting MongoDB."""
    collection = Mock()
    current = saved_dinner()
    current.update(split_type="exact", split_values={A: 334, B: 333, C: 333})
    with pytest.raises(ValueError, match="invalid_split_total"):
        store.edit_expense(collection, current, A, 1, {"amount_cents": 1100})
    collection.update_one.assert_not_called()


def test_delete():
    """Require creator, group, ID and version for deletion too."""
    collection = Mock()
    current = saved_dinner()
    with pytest.raises(store.ExpenseWriteError, match="forbidden"):
        store.delete_expense(collection, current, B, 1)
    collection.delete_one.assert_not_called()
    collection.delete_one.return_value.deleted_count = 1
    store.delete_expense(collection, current, A, 1)
    collection.delete_one.assert_called_once_with(
        {key: current[key] for key in ("_id", "group_id", "creator_id", "version")}
    )


def test_stale_delete():
    """A concurrent edit prevents a stale deletion."""
    collection = Mock()
    collection.delete_one.return_value.deleted_count = 0
    with pytest.raises(store.ExpenseWriteError, match="expense_conflict") as error:
        store.delete_expense(collection, saved_dinner(), A, 1)
    assert error.value.status == 409


def test_delete_timeout():
    """Even a delete with a lost reply must not be replayed."""
    collection = Mock()
    collection.delete_one.side_effect = NetworkTimeout("internal")
    with pytest.raises(store.ExpenseWriteError, match="expense_reload_required"):
        store.delete_expense(collection, saved_dinner(), A, 1)
    collection.delete_one.assert_called_once()


def test_keyed_undo():
    """Only the indexed fields and deletion flag survive. MongoDB keeps _id."""
    collection = Mock()
    current = dict(saved_dinner(), submission_key="a" * 32)
    collection.replace_one.return_value.matched_count = 1
    store.delete_expense(collection, current, A, 1)
    collection.replace_one.assert_called_once_with(
        {k: current[k] for k in ("_id", "group_id", "creator_id", "version")},
        {
            "group_id": ObjectId(GROUP),
            "creator_id": ObjectId(A),
            "submission_key": "a" * 32,
            "deleted": True,
        },
    )
    collection.delete_one.assert_not_called()


def test_keyed_undo_conflict_and_timeout():
    """Neither a stale Undo nor a lost reply may trigger another write."""
    collection = Mock()
    current = dict(saved_dinner(), submission_key="a" * 32)
    with pytest.raises(store.ExpenseWriteError, match="expense_conflict"):
        store.delete_expense(collection, current, A, 2)
    collection.replace_one.assert_not_called()
    collection.replace_one.return_value.matched_count = 0
    with pytest.raises(store.ExpenseWriteError, match="expense_conflict"):
        store.delete_expense(collection, current, A, 1)
    collection.replace_one.side_effect = NetworkTimeout("internal")
    with pytest.raises(store.ExpenseWriteError, match="expense_reload_required"):
        store.delete_expense(collection, current, A, 1)
    assert collection.replace_one.call_count == 2
    collection.delete_one.assert_not_called()


@pytest.mark.parametrize(
    "labels,code,status",
    [
        (["TransientTransactionError"], "expense_conflict", 409),
        (["UnknownTransactionCommitResult"], "expense_reload_required", 503),
    ],
)
def test_conflicting_expense_is_not_replayed(labels, code, status):
    """Only a known write conflict may be reported as a rejected expense."""
    collection = Mock()
    collection.insert_one.side_effect = OperationFailure(
        "write conflict", 112, {"errorLabels": labels}
    )
    with pytest.raises(store.ExpenseWriteError, match=code) as failure:
        store.create_expense(collection, GROUP, A, REQUEST)
    assert failure.value.status == status
    collection.insert_one.assert_called_once()
