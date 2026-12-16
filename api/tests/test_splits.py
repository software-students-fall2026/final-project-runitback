"""Check expense validation and cent allocation by user ID."""

import json
from copy import deepcopy
from itertools import permutations
from pathlib import Path

import pytest

from api.splits import calculate_split

A, B, C = (f"{number:024x}" for number in range(1, 4))


@pytest.mark.parametrize("amount", [0, -1, True, 1.0, "100", None])
def test_invalid_amount(amount):
    """Reject values that would require coercion or rounding."""
    with pytest.raises(ValueError, match="invalid_amount"):
        calculate_split(amount, [A])


@pytest.mark.parametrize("ids", [[], None, A, [""], [None], [A, []], ["z" * 24]])
def test_invalid_participants(ids):
    """Require a nonempty list of user IDs."""
    with pytest.raises(ValueError, match="invalid_participants"):
        calculate_split(100, ids)


def test_duplicate_participant():
    """Reject repeated IDs before building a lookup by ID."""
    with pytest.raises(ValueError, match="duplicate_participant"):
        calculate_split(100, [A, B, A])


def test_valid_selection():
    """A single participant can cover the smallest expense."""
    assert calculate_split(1, [A]) == [{"user_id": A, "amount_cents": 1}]


def check_split(total, ids, expected, mode="equal", values=None):
    """Check each ID and the total for every selection order."""
    for order in permutations(ids):
        rows = calculate_split(total, list(order), mode, values)
        assert [row["user_id"] for row in rows] == sorted(ids)
        # Numeric equality alone accepts floats and booleans as cents.
        assert {type(row["amount_cents"]) for row in rows} == {int}
        assert sum(row["amount_cents"] for row in rows) == total
        assert {row["user_id"]: row["amount_cents"] for row in rows} == expected


def test_equal():
    """Give tied cents to the lowest IDs even for tiny bills."""
    check_split(1000, [A, B, C], {A: 334, B: 333, C: 333})
    check_split(1, [A, B, C], {A: 1, B: 0, C: 0})
    check_split(10, [B], {B: 10})


def test_unknown_or_inconsistent_mode():
    """Avoid silently treating an invalid split as equal."""
    with pytest.raises(ValueError, match="invalid_split_type"):
        calculate_split(10, [A], "other")
    with pytest.raises(ValueError, match="unexpected_split_values"):
        calculate_split(10, [A], "equal", {A: 10})


def test_exact():
    """Preserve the chosen cents including explicit zeroes."""
    check_split(
        1000, [A, B, C], {A: 0, B: 400, C: 600}, "exact", {C: 600, A: 0, B: 400}
    )


@pytest.mark.parametrize(
    "values", [None, [], {A: 100}, {A: 50, C: 50}, {A: 50, B: 50, C: 0}]
)
def test_mismatched_users(values):
    """An excluded user cannot receive an allocation."""
    with pytest.raises(ValueError, match="invalid_split_participants"):
        calculate_split(100, [A, B], "exact", values)


@pytest.mark.parametrize("value", [-1, 1.0, True, "1", None])
def test_invalid_exact_value(value):
    """Reject invalid units even if their numeric total could match."""
    with pytest.raises(ValueError, match="invalid_split_value"):
        calculate_split(100, [A, B], "exact", {A: value, B: 99})


@pytest.mark.parametrize("total", [999, 1001])
def test_wrong_exact_total(total):
    """Catch even a one-cent discrepancy."""
    with pytest.raises(ValueError, match="invalid_split_total"):
        calculate_split(1000, [A], "exact", {A: total})


def test_percentage():
    """The highest remainder wins even when its ID is last."""
    check_split(
        1000,
        [A, B, C],
        {A: 500, B: 300, C: 200},
        "percentage",
        {A: 5000, B: 3000, C: 2000},
    )
    check_split(
        7, [A, B, C], {A: 1, B: 2, C: 4}, "percentage", {A: 2000, B: 3000, C: 5000}
    )
    check_split(
        1, [A, B, C], {A: 0, B: 1, C: 0}, "percentage", {A: 0, B: 5000, C: 5000}
    )


@pytest.mark.parametrize("value", [9999, 10001])
def test_invalid_percentage(value):
    """Require integer basis points totaling exactly 10,000."""
    with pytest.raises(ValueError, match="invalid_split_total"):
        calculate_split(100, [A], "percentage", {A: value})


@pytest.mark.parametrize("value", [-1, 1.0, True])
def test_invalid_basis_points(value):
    """A valid sum cannot make a negative or non-integer input valid."""
    with pytest.raises(ValueError, match="invalid_split_value"):
        calculate_split(100, [A, B], "percentage", {A: value, B: 10000 - value})


def test_shares():
    """Rank unequal fractions first and resolve a tie at the cutoff by ID."""
    check_split(1000, [A, B, C], {A: 500, B: 250, C: 250}, "shares", {A: 2, B: 1, C: 1})
    check_split(2, [A, B, C], {A: 1, B: 0, C: 1}, "shares", {A: 1, B: 1, C: 2})
    check_split(2**53 + 1, [A, B], {A: 2**52 + 1, B: 2**52}, "shares", {A: 1, B: 1})


@pytest.mark.parametrize("value", [0, -1, 1.5, True, "1"])
def test_invalid_weight(value):
    """Every selected participant needs a positive integer weight."""
    with pytest.raises(ValueError, match="invalid_split_value"):
        calculate_split(100, [A, B], "shares", {A: 1, B: value})


def test_dinner_edits():
    """Recompute from current inputs without overwriting the saved dinner."""
    path = Path(__file__).resolve().parents[2] / "tests" / "dinner.json"
    dinner = json.loads(path.read_text(encoding="utf-8"))
    request = dinner["expense_request"]
    original = deepcopy(request)
    ids = request["participant_ids"]
    rows = calculate_split(request["amount_cents"], ids, request["split_type"])
    assert rows == dinner["expense"]["allocations"]
    edited = calculate_split(1100, ids)
    assert edited == [
        {"user_id": A, "amount_cents": 367},
        {"user_id": B, "amount_cents": 367},
        {"user_id": C, "amount_cents": 366},
    ]
    assert sum(row["amount_cents"] for row in edited) == 1100
    check_split(1100, [C, B], {B: 550, C: 550})
    assert rows == dinner["expense"]["allocations"]
    assert request == original


@pytest.mark.parametrize(
    "mode,values",
    [
        ("exact", {B: 700, A: 300}),
        ("percentage", {B: 7000, A: 3000}),
        ("shares", {B: 7, A: 3}),
    ],
)
def test_split_inputs_unchanged(mode, values):
    """Changing a result cannot affect the next calculation."""
    ids = [B, A]
    original = values.copy()
    rows = calculate_split(1000, ids, mode, values)
    rows[0]["amount_cents"] = 0
    assert calculate_split(1000, ids, mode, values)[0]["amount_cents"] == 300
    assert ids == [B, A]
    assert values == original
