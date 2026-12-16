"""Validate expense requests and serialize saved expenses for JSON."""

from datetime import date, timezone

from api.splits import calculate_split, is_user_id

REQUIRED_EXPENSE_FIELDS = {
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
    if not isinstance(data, dict) or not REQUIRED_EXPENSE_FIELDS <= data.keys():
        raise ValueError("invalid_expense_fields")
    if data.keys() - REQUIRED_EXPENSE_FIELDS - {"split_values"}:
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


def _utc_timestamp(value):
    """PyMongo returns naive UTC datetimes by default."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def serialize_expense(document):
    """Expose only public fields, using the allocations saved with the bill."""
    result = {
        "id": str(document["_id"]),
        "version": document["version"],
        "group_id": str(document["group_id"]),
        "creator_id": str(document["creator_id"]),
        "description": document["description"],
        "expense_date": document["expense_date"],
        "amount_cents": document["amount_cents"],
        "payer_id": str(document["payer_id"]),
        "split_type": document["split_type"],
        "participant_ids": [str(uid) for uid in document["participant_ids"]],
        "allocations": [
            {"user_id": str(row["user_id"]), "amount_cents": row["amount_cents"]}
            for row in document["allocations"]
        ],
    }
    if "split_values" in document:
        result["split_values"] = document["split_values"].copy()
    for field in ("created_at", "updated_at"):
        if field in document:
            result[field] = _utc_timestamp(document[field])
    return result
