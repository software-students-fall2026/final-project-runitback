"""Money and percentage inputs must survive conversion exactly."""

import pytest

from web.expense_form import amount_cents, basis_points


@pytest.mark.parametrize(
    "text,cents",
    [
        ("30", 3000),
        (" 0.29 ", 29),
        (".5", 50),
        ("10.01", 1001),
        ("92233720368547758.07", 2**63 - 1),
    ],
)
def test_dollars(text, cents):
    """Preserve even amounts that float operations would round."""
    result = amount_cents(text)
    assert isinstance(result, int) and not isinstance(result, bool)
    assert result == cents


@pytest.mark.parametrize("text", ["", " ", ".", "-1", "1.005", "NaN", "1e2", "1,20"])
def test_invalid_number(text):
    """Only accept ordinary decimal input."""
    for convert in (amount_cents, basis_points):
        with pytest.raises(ValueError):
            convert(text)


def test_limits():
    """Zero is valid only for percentages."""
    assert basis_points("0") == 0
    assert basis_points("33.33") == 3333
    assert basis_points("100") == 10000
    with pytest.raises(ValueError):
        basis_points("100.01")
    for text in ("0", "92233720368547758.08"):
        with pytest.raises(ValueError):
            amount_cents(text)
