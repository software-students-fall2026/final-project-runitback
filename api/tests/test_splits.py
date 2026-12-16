"""Check expense validation and cent allocation by user ID."""

from itertools import permutations

import pytest

from api.splits import calculate_split, validate_expense

A, B, C = (f"{number:024x}" for number in range(1, 4))


@pytest.mark.parametrize("amount", [0, -1, True, 1.0, "100", None])
def test_invalid_amount(amount):
    """Reject values that would require coercion or rounding."""
    with pytest.raises(ValueError, match="invalid_amount"):
        validate_expense(amount, [A])


@pytest.mark.parametrize("ids", [[], None, A, [""], [None], [A, []], ["z" * 24]])
def test_invalid_participants(ids):
    """Require a nonempty list of user IDs."""
    with pytest.raises(ValueError, match="invalid_participants"):
        validate_expense(100, ids)


def test_duplicate_participant():
    """Reject repeated IDs before building a lookup by ID."""
    with pytest.raises(ValueError, match="duplicate_participant"):
        validate_expense(100, [A, B, A])


def test_valid_selection():
    """A single participant can cover the smallest expense."""
    validate_expense(1, [A])


def check_split(total, ids, expected, mode="equal", values=None):
    """Check each ID and the total for every selection order."""
    for order in permutations(ids):
        rows = calculate_split(total, list(order), mode, values)
        assert [row["user_id"] for row in rows] == sorted(ids)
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
