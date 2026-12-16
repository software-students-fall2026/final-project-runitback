"""Exercise net balances using the shared dinner and integer cents."""

import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock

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


def pizza_and_cab():
    """Use the same two saved bills for balances and the Insights query."""
    brian, mihir, theo = MEMBERS
    expenses = [
        {
            "_id": ObjectId(f"{number:024x}"),
            "group_id": ObjectId(GROUP),
            "description": description,
            "expense_date": date,
            "payer_id": ObjectId(payer),
            "amount_cents": total,
            "allocations": [
                {"user_id": ObjectId(uid), "amount_cents": share} for uid in MEMBERS
            ],
        }
        for number, description, date, payer, total, share in [
            (7, "Pizza", "2026-12-15", brian, 6000, 2000),
            (8, "Cab", "2026-12-16", mihir, 3000, 1000),
        ]
    ]
    pending = dict(
        PAYMENT,
        payer_id=theo,
        recipient_id=brian,
        amount_cents=3000,
        status="pending",
        confirmed_at=None,
    )
    confirmed = dict(pending, status="confirmed", confirmed_at="2026-12-16T21:00:00Z")
    return expenses, pending, confirmed


def test_pizza_and_cab():
    """Theo settles with Brian once, without changing either saved bill."""
    brian, mihir, theo = MEMBERS
    expenses, pending, confirmed = pizza_and_cab()
    original = deepcopy(expenses)
    before = calculate_balances(GROUP, MEMBERS, expenses, [])
    assert before == [
        {"user_id": brian, "balance_cents": 3000},
        {"user_id": mihir, "balance_cents": 0},
        {"user_id": theo, "balance_cents": -3000},
    ]
    assert calculate_balances(GROUP, MEMBERS, expenses, [pending]) == before
    settled = [{"user_id": uid, "balance_cents": 0} for uid in MEMBERS]
    assert calculate_balances(GROUP, MEMBERS, expenses, [confirmed]) == settled
    assert (
        calculate_balances(GROUP, MEMBERS, expenses, [confirmed, confirmed.copy()])
        == settled
    )
    assert expenses == original


def test_settlement_preserves_insights():
    """Check Linh's real spending calculations when both features are present."""
    insights = pytest.importorskip(
        "api.insights", reason="Requires Linh's Insights feature (PR #12)"
    )
    expenses, pending, confirmed = pizza_and_cab()
    original = deepcopy(expenses)
    group_id = ObjectId(GROUP)
    members = [ObjectId(uid) for uid in MEMBERS]
    database = MagicMock()
    database.__getitem__.side_effect = lambda name: getattr(database, name)
    database["groups"].find_one.return_value = {"_id": group_id, "member_ids": members}
    database["expenses"].find.return_value = expenses

    for payments in ([], [pending], [confirmed], [confirmed, confirmed.copy()]):
        database["repayments"].find.return_value = payments
        calculate_balances(GROUP, MEMBERS, expenses, payments)
        summary = insights.detailed_group_insights(
            database, group_id, members[2], month="2026-12"
        )
        assert expenses == original
        database["repayments"].find.assert_not_called()
        assert summary["expense_count"] == 2
        assert summary["total_cents"] == summary["group_spending_cents"] == 9000
        assert summary["personal_share_cents"] == 3000
        assert summary["amount_paid_cents"] == 0
        assert summary["largest_expense"]["description"] == "Pizza"
        assert summary["paid_by_member"] == [
            {"user_id": uid, "amount_cents": amount}
            for uid, amount in zip(MEMBERS, [6000, 3000, 0], strict=True)
        ]
        assert summary["spending_over_time"] == [
            {"period": "2026-12-15", "amount_cents": 6000},
            {"period": "2026-12-16", "amount_cents": 3000},
        ]


def test_repeated_payment_in_storage_and_json():
    """One repayment can appear with a MongoDB ID or a public JSON ID."""
    stored = dict(
        PAYMENT,
        group_id=ObjectId(GROUP),
        payer_id=ObjectId(B),
        recipient_id=ObjectId(A),
    )
    stored["_id"] = ObjectId(stored.pop("id"))
    for payments in ([stored, PAYMENT], [PAYMENT, stored]):
        assert (
            calculate_balances(GROUP, MEMBERS, [BILL], payments) == DINNER["balances"]
        )


def test_pending_copy_does_not_hide_confirmation():
    """Seeing an earlier pending version first or last has no financial effect."""
    pending = dict(PAYMENT, status="pending", confirmed_at=None)
    for payments in ([pending, PAYMENT], [PAYMENT, pending]):
        result = calculate_balances(GROUP, MEMBERS, [BILL], payments)
        assert result == DINNER["balances"]


def test_distinct_payments_with_identical_amounts():
    """Matching payer, recipient and amount alone do not identify a retry."""
    first = dict(PAYMENT, amount_cents=100)
    second = dict(first, id="0" * 23 + "7")
    rows = calculate_balances(GROUP, MEMBERS, [BILL], [first, second, first])
    assert [row["balance_cents"] for row in rows] == [466, -133, -333]
    for row in rows:
        assert isinstance(row["balance_cents"], int)
        assert not isinstance(row["balance_cents"], bool)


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


def test_equivalent_repayment_ids():
    """Hexadecimal case and matching ID fields still identify one transfer."""
    payment = dict(PAYMENT, id="abc123" * 4)
    repeated = dict(payment, id=payment["id"].upper())
    both = dict(repeated, _id=ObjectId(payment["id"]))
    result = calculate_balances(GROUP, MEMBERS, [BILL], [payment, repeated, both])
    assert result == DINNER["balances"]


def test_pending_payment_without_id():
    """A pending entry never changes balances, even before assignment of an ID."""
    pending = dict(PAYMENT, status="pending", confirmed_at=None)
    del pending["id"]
    before = calculate_balances(GROUP, MEMBERS, [BILL], [])
    assert calculate_balances(GROUP, MEMBERS, [BILL], [pending]) == before


@pytest.mark.parametrize(
    "change", [{"amount_cents": 12}, {"payer_id": C}, {"recipient_id": C}]
)
def test_conflicting_confirmation(change):
    """Never choose one of two incompatible copies based on input order."""
    other = dict(PAYMENT, **change)
    for payments in ([PAYMENT, other], [other, PAYMENT]):
        with pytest.raises(ValueError, match="conflicting_repayment"):
            calculate_balances(GROUP, MEMBERS, [BILL], payments)


def test_group_check_precedes_duplicate_check():
    """A repeat ID cannot conceal a payment belonging to another group."""
    foreign = dict(PAYMENT, group_id="0" * 23 + "8")
    with pytest.raises(ValueError, match="wrong_group"):
        calculate_balances(GROUP, MEMBERS, [BILL], [PAYMENT, foreign])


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
