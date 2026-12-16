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


def test_undo_does_not_adjust_repayments_or_other_bills():
    """A deleted record contributes nothing, even in an unfiltered input."""
    marker = {
        "group_id": GROUP,
        "creator_id": A,
        "submission_key": "a" * 32,
        "deleted": True,
    }
    assert calculate_balances(GROUP, MEMBERS, [marker], []) == calculate_balances(
        GROUP, MEMBERS, [], []
    )
    assert (
        calculate_balances(GROUP, MEMBERS, [marker, BILL], [PAYMENT])
        == DINNER["balances"]
    )
