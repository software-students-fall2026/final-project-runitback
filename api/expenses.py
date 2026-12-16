"""Validate complete expense requests independently of HTTP and storage."""

from datetime import date

from api.splits import calculate_split, is_user_id

_REQUIRED = {
    "description",
    "expense_date",
    "payer_id",
    "amount_cents",
    "participant_ids",
    "split_type",
}


def _validate_date(value):
    """Require the calendar date format used for monthly insights."""
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_expense_date") from exc
    if parsed.isoformat() != value:
        raise ValueError("invalid_expense_date")


def validate_expense_request(data):
    """Return fresh expense fields and calculated allocations for a full input."""
    if not isinstance(data, dict) or not _REQUIRED <= data.keys():
        raise ValueError("invalid_expense_fields")
    if data.keys() - _REQUIRED - {"split_values"}:
        raise ValueError("invalid_expense_fields")
    description = data["description"]
    if not isinstance(description, str) or not description.strip():
        raise ValueError("invalid_description")
    _validate_date(data["expense_date"])
    if not is_user_id(data["payer_id"]):
        raise ValueError("invalid_payer")
    if data["split_type"] == "equal" and "split_values" in data:
        raise ValueError("unexpected_split_values")

    values = data.get("split_values")
    allocations = calculate_split(
        data["amount_cents"], data["participant_ids"], data["split_type"], values
    )
    # BSON stores integers up to the signed 64-bit limit.
    if data["amount_cents"] >= 2**63:
        raise ValueError("invalid_amount")
    if values and max(values.values()) >= 2**63:
        raise ValueError("invalid_split_value")

    result = dict(data)
    result["description"] = description.strip()
    result["participant_ids"] = data["participant_ids"].copy()
    if values:
        result["split_values"] = values.copy()
    result["allocations"] = allocations
    return result
