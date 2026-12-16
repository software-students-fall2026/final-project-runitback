"""Convert decimal form inputs to the integer units used by the API."""

from datetime import date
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


def _shares(text):
    value = text.strip()
    if not re.fullmatch("[0-9]{1,19}", value) or not 0 < int(value) < 2**63:
        raise ValueError("Use a positive whole number of shares.")
    return int(value)


def _split(form, participants):
    """Only forward the active method and included members to the API."""
    method = form.get("split_type", "equal")
    if method == "equal":
        return {"split_type": method}
    converters = {"exact": _hundredths, "percentage": basis_points, "shares": _shares}
    if method not in converters:
        raise ValueError("Choose a split method.")
    values = {}
    for uid in participants:
        raw = form.get(f"{method}_{uid}", "")
        if not raw.strip():
            raise ValueError("Enter a value for each selected person.")
        values[uid] = converters[method](raw)
    return {"split_type": method, "split_values": values}


def expense_input(form, group):
    """Build the API payload from a signed group form, never trusting membership."""
    amount = amount_cents(form.get("amount", ""))
    description = form.get("description", "").strip()
    if not description:
        raise ValueError("Enter a description.")
    members = group["member_ids"]
    payer = form.get("payer_id", group["user_id"])
    participants = form.getlist("participant_ids")
    if payer not in members:
        raise ValueError("Choose a payer from this group.")
    if (
        not participants
        or len(set(participants)) != len(participants)
        or not set(participants).issubset(members)
    ):
        raise ValueError("Choose one or more group members to split the expense.")
    day = form.get("expense_date", date.today().isoformat())
    try:
        parsed = date.fromisoformat(day)
    except ValueError as error:
        raise ValueError("Enter a valid expense date.") from error
    return {
        "amount_cents": amount,
        "description": description,
        "expense_date": parsed.isoformat(),
        "payer_id": payer,
        "participant_ids": participants,
        **_split(form, participants),
    }


def edit_input(bill):
    """Restore the original split inputs, not the rounded shares."""
    data = {
        "description": bill["description"],
        "expense_date": bill["expense_date"],
        "payer_id": bill["payer_id"],
        "participant_ids": bill["participant_ids"],
        "split_type": bill["split_type"],
        "amount": _decimal(bill["amount_cents"]),
    }
    for uid, value in bill.get("split_values", {}).items():
        mode = bill["split_type"]
        data[f"{mode}_{uid}"] = str(value) if mode == "shares" else _decimal(value)
    return data


def _decimal(value):
    return f"{value // 100}.{value % 100:02d}"
