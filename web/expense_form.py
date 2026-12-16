"""Convert decimal form inputs to the integer units used by the API."""

import re


def _hundredths(text):
    match = re.fullmatch(r"([0-9]{0,17})(?:\.([0-9]{1,2}))?", text.strip())
    if not match or not any(match.groups()):
        raise ValueError("Use a number with up to two decimal places.")
    whole, fraction = match.groups()
    return int(whole or "0") * 100 + int((fraction or "").ljust(2, "0"))


def amount_cents(text):
    """Reject fractions of a cent instead of rounding the bill."""
    cents = _hundredths(text)
    if not 0 < cents < 2**63:
        raise ValueError("Enter a positive amount within the supported range.")
    return cents


def basis_points(text):
    """Convert one percentage. The API checks the combined total."""
    points = _hundredths(text)
    if points > 10000:
        raise ValueError("Enter a percentage between 0 and 100.")
    return points
