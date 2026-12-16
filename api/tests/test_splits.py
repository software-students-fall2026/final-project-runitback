"""Check expense validation and cent allocation by user ID."""

import pytest

from api.splits import validate_expense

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
