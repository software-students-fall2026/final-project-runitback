"""Exercise the expense contract without Flask or a database server."""

import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import pytest
from bson import BSON, ObjectId

from api.expenses import serialize_expense, validate_expense_request

DINNER = json.loads(
    (Path(__file__).resolve().parents[2] / "tests/dinner.json").read_text(
        encoding="utf-8"
    )
)
REQUEST = DINNER["expense_request"]
A, B, C = DINNER["group"]["member_ids"]


def test_dinner_request():
    """Calculate the published dinner without accepting saved fields."""
    fields = validate_expense_request(REQUEST)
    assert fields == {**REQUEST, "allocations": DINNER["expense"]["allocations"]}


@pytest.mark.parametrize(
    "mode,values",
    [
        ("exact", {B: 400, C: 600}),
        ("percentage", {B: 4000, C: 6000}),
        ("shares", {B: 2, C: 3}),
    ],
)
def test_custom_split_without_payer(mode, values):
    """An excluded payer can pay for others, and inputs remain independent."""
    data = dict(
        REQUEST,
        description="  Dinner  ",
        expense_date="2024-02-29",
        participant_ids=[C, B],
        split_type=mode,
        split_values=values,
    )
    original = deepcopy(data)
    fields = validate_expense_request(data)
    assert fields["description"] == "Dinner"
    assert fields["payer_id"] == A
    assert fields["allocations"] == [
        {"user_id": B, "amount_cents": 400},
        {"user_id": C, "amount_cents": 600},
    ]
    fields["participant_ids"].clear()
    fields["split_values"].clear()
    assert data == original


@pytest.mark.parametrize("data", [None, [], "Pizza", {}])
def test_invalid_body(data):
    """Require a complete JSON object."""
    with pytest.raises(ValueError, match="invalid_expense_fields"):
        validate_expense_request(data)


@pytest.mark.parametrize("key", REQUEST)
def test_missing_field(key):
    """Creation requires each field from the shared example."""
    with pytest.raises(ValueError, match="invalid_expense_fields"):
        validate_expense_request({k: v for k, v in REQUEST.items() if k != key})


@pytest.mark.parametrize(
    "key",
    [
        "id",
        "_id",
        "creator_id",
        "group_id",
        "created_at",
        "updated_at",
        "allocations",
        "$set",
    ],
)
def test_server_fields(key):
    """Do not trust identity, saved fields or database operators from JSON."""
    with pytest.raises(ValueError, match="invalid_expense_fields"):
        validate_expense_request({**REQUEST, key: A})


@pytest.mark.parametrize(
    "changes,error",
    [
        ({"description": " \t"}, "invalid_description"),
        ({"description": 3}, "invalid_description"),
        ({"expense_date": "2026-02-29"}, "invalid_expense_date"),
        ({"expense_date": "20261215"}, "invalid_expense_date"),
        ({"expense_date": "2026-W51-2"}, "invalid_expense_date"),
        ({"expense_date": None}, "invalid_expense_date"),
        ({"payer_id": "A" * 24}, "invalid_payer"),
        ({"payer_id": None}, "invalid_payer"),
        ({"amount_cents": True}, "invalid_amount"),
        ({"amount_cents": 2**63}, "invalid_amount"),
        ({"participant_ids": [B, B]}, "duplicate_participant"),
        ({"split_type": "other"}, "invalid_split_type"),
        ({"split_values": None}, "unexpected_split_values"),
        (
            {"split_type": "exact", "split_values": {A: 333, B: 333, C: 333}},
            "invalid_split_total",
        ),
        (
            {"split_type": "shares", "split_values": {A: 2**63, B: 1, C: 1}},
            "invalid_split_value",
        ),
    ],
)
def test_invalid_request(changes, error):
    """Forward split errors and reject fields that cannot be stored."""
    with pytest.raises(ValueError, match=error):
        validate_expense_request({**REQUEST, **changes})


def _stored_dinner():
    """Use the same BSON types a MongoDB read would return."""
    doc = deepcopy(DINNER["expense"])
    doc["_id"] = ObjectId(doc.pop("id"))
    for key in ("creator_id", "group_id", "payer_id"):
        doc[key] = ObjectId(doc[key])
    doc["participant_ids"] = [ObjectId(uid) for uid in doc["participant_ids"]]
    for row in doc["allocations"]:
        row["user_id"] = ObjectId(row["user_id"])
    return doc


def test_serialize_dinner():
    """Return the exact public example and omit internal fields at both levels."""
    doc = _stored_dinner()
    doc["internal"] = "private"
    doc["allocations"][0]["internal"] = True
    stored = BSON.encode(doc).decode()
    before = deepcopy(stored)
    result = serialize_expense(stored)
    assert json.loads(json.dumps(result)) == DINNER["expense"]
    result["participant_ids"].clear()
    result["allocations"][0]["amount_cents"] = 0
    assert stored == before


def test_serialize_timestamps():
    """A UTC audit timestamp may fall on a different day than the dinner."""
    doc = _stored_dinner()
    doc["created_at"] = datetime(2026, 12, 15, 23, 30, tzinfo=timezone.utc)
    stored = BSON.encode(doc).decode()
    assert stored["created_at"].tzinfo is None
    created = serialize_expense(stored)
    assert created["created_at"] == "2026-12-15T23:30:00Z"
    assert "updated_at" not in created
    stored["updated_at"] = datetime.fromisoformat("2026-12-15T21:00:00-05:00")
    edited = serialize_expense(stored)
    assert edited["updated_at"] == "2026-12-16T02:00:00Z"
    assert edited["expense_date"] == "2026-12-15"


def test_serialize_saved_split():
    """A read preserves saved cents and makes a fresh copy of custom inputs."""
    doc = _stored_dinner()
    doc["split_type"] = "shares"
    doc["split_values"] = {A: 1, B: 1, C: 1}
    # A historical bill can use a different tiebreaker.
    doc["allocations"][0]["amount_cents"] = 333
    doc["allocations"][2]["amount_cents"] = 334
    stored = BSON.encode(doc).decode()
    result = serialize_expense(stored)
    assert [row["amount_cents"] for row in result["allocations"]] == [333, 333, 334]
    assert result["split_values"] == {A: 1, B: 1, C: 1}
    result["split_values"].clear()
    assert stored["split_values"] == {A: 1, B: 1, C: 1}
