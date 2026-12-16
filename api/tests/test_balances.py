"""Exercise net balances using the shared dinner and integer cents."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from bson import ObjectId

from api.balances import calculate_balances

DINNER = json.loads(
    (Path(__file__).resolve().parents[2] / "tests/dinner.json").read_text(
        encoding="utf-8"
    )
)
GROUP = DINNER["group"]["id"]
MEMBERS = DINNER["group"]["member_ids"]
A, B, C = MEMBERS
BILL = DINNER["expense"]
PAYMENT = DINNER["repayment"]


def test_empty_history():
    """Include every current member with zero cents, even before the first bill."""
    assert calculate_balances(GROUP, reversed(MEMBERS), [], []) == [
        {"user_id": uid, "balance_cents": 0} for uid in MEMBERS
    ]


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"id": None},
        {"id": ""},
        {"id": "a" * 23},
        {"id": "g" * 24},
        {"id": 10**23},
        {"_id": b"a" * 12},
        {"_id": "invalid"},
        {"_id": ObjectId(PAYMENT["id"]), "id": "f" * 24},
    ],
)
def test_invalid_confirmation_id(fields):
    """An unidentified or ambiguous confirmation invalidates the calculation."""
    payment = PAYMENT.copy()
    del payment["id"]
    payment.update(fields)
    with pytest.raises(ValueError, match="invalid_repayment_id"):
        calculate_balances(GROUP, MEMBERS, [BILL], [PAYMENT, payment])


def test_pending_payment_without_id():
    """A pending entry never changes balances, even before assignment of an ID."""
    pending = dict(PAYMENT, status="pending", confirmed_at=None)
    del pending["id"]
    before = calculate_balances(GROUP, MEMBERS, [BILL], [])
    assert calculate_balances(GROUP, MEMBERS, [BILL], [pending]) == before


def test_confirmed_repayment():
    """Bea's confirmed payment settles her debt and leaves spending unchanged."""
    original = deepcopy(DINNER)
    pending = dict(PAYMENT, status="pending", confirmed_at=None)
    before = calculate_balances(GROUP, MEMBERS, [BILL], [])
    assert [r["balance_cents"] for r in before] == [666, -333, -333]
    assert calculate_balances(GROUP, MEMBERS, [BILL], [pending]) == before
    result = calculate_balances(GROUP, MEMBERS, [BILL], [PAYMENT])
    assert result == DINNER["balances"]
    assert sum(row["balance_cents"] for row in result) == 0
    assert (
        DINNER == original and BILL["amount_cents"] == DINNER["insights"]["total_cents"]
    )


def test_saved_allocations_and_history():
    """An excluded payer, former participant and new member all keep their rows."""
    new_member = "0" * 23 + "9"
    expense = dict(
        BILL,
        group_id=ObjectId(GROUP),
        payer_id=ObjectId(A),
        participant_ids=[B, C],
        split_type="exact",
        split_values={B: 700, C: 300},
        allocations=[
            {"user_id": ObjectId(B), "amount_cents": 700},
            {"user_id": ObjectId(C), "amount_cents": 300},
        ],
    )
    rows = calculate_balances(
        GROUP, [ObjectId(A), ObjectId(B), ObjectId(new_member)], [expense], []
    )
    assert {row["user_id"]: row["balance_cents"] for row in rows} == {
        A: 1000,
        B: -700,
        C: -300,
        new_member: 0,
    }


def test_multiple_bills():
    """Combine multiple payers and zero-cent shares independently of order."""
    second = dict(
        BILL,
        payer_id=B,
        amount_cents=1,
        allocations=[
            {"user_id": A, "amount_cents": 1},
            {"user_id": B, "amount_cents": 0},
            {"user_id": C, "amount_cents": 0},
        ],
    )
    result = calculate_balances(GROUP, reversed(MEMBERS), [second, BILL], [])
    assert [row["balance_cents"] for row in result] == [665, -332, -333]


@pytest.mark.parametrize(
    "expense,payment,reason",
    [
        (dict(BILL, group_id=A), PAYMENT, "wrong_group"),
        (BILL, dict(PAYMENT, group_id=A), "wrong_group"),
        (dict(BILL, amount_cents=1001), PAYMENT, "invalid_split_total"),
        (BILL, dict(PAYMENT, amount_cents=True), "invalid_amount"),
        (BILL, dict(PAYMENT, status="unknown"), "invalid_repayment_status"),
    ],
)
def test_invalid_records(expense, payment, reason):
    """A mixed group or corrupt financial record must not produce a balance."""
    with pytest.raises(ValueError, match=reason):
        calculate_balances(GROUP, MEMBERS, [expense], [payment])
