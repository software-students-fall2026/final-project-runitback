"""Allocate expenses in integer cents without changing the caller's inputs."""

import re


def _is_integer(value):
    """Python booleans are integers, but cannot represent expense inputs."""
    return isinstance(value, int) and not isinstance(value, bool)


def is_user_id(value):
    """Payers and participants use the same canonical user ID format."""
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{24}", value) is not None


def validate_expense(amount_cents, participant_ids):
    """Require positive cents and distinct, canonical user IDs."""
    if not _is_integer(amount_cents) or amount_cents <= 0:
        raise ValueError("invalid_amount")
    if not isinstance(participant_ids, list) or not participant_ids:
        raise ValueError("invalid_participants")
    for user_id in participant_ids:
        if not is_user_id(user_id):
            raise ValueError("invalid_participants")
    if len(set(participant_ids)) != len(participant_ids):
        raise ValueError("duplicate_participant")


def _apportion(amount_cents, weights):
    """Award leftover cents by descending remainder, then ascending ID."""
    total = sum(weights.values())
    cents = {}
    remainders = {}
    for user_id, weight in weights.items():
        cents[user_id], remainders[user_id] = divmod(amount_cents * weight, total)
    remaining = amount_cents - sum(cents.values())
    ranked = sorted(weights, key=lambda uid: (-remainders[uid], uid))
    for user_id in ranked[:remaining]:
        cents[user_id] += 1
    return cents


def _validate_values(participant_ids, values, minimum, required_total=None):
    """Check the selected users and units before doing arithmetic."""
    if not isinstance(values, dict) or set(values) != set(participant_ids):
        raise ValueError("invalid_split_participants")
    if any(not _is_integer(value) or value < minimum for value in values.values()):
        raise ValueError("invalid_split_value")
    if required_total is not None and sum(values.values()) != required_total:
        raise ValueError("invalid_split_total")


def calculate_split(
    amount_cents, participant_ids, split_type="equal", split_values=None
):
    """Return new allocation rows in user ID order for a single expense."""
    validate_expense(amount_cents, participant_ids)
    if split_type == "equal":
        if split_values is not None:
            raise ValueError("unexpected_split_values")
        cents = _apportion(amount_cents, dict.fromkeys(participant_ids, 1))
    elif split_type == "exact":
        _validate_values(participant_ids, split_values, 0, amount_cents)
        cents = split_values
    elif split_type == "percentage":
        _validate_values(participant_ids, split_values, 0, 10_000)
        cents = _apportion(amount_cents, split_values)
    elif split_type == "shares":
        _validate_values(participant_ids, split_values, 1)
        cents = _apportion(amount_cents, split_values)
    else:
        raise ValueError("invalid_split_type")
    return [
        {"user_id": uid, "amount_cents": cents[uid]} for uid in sorted(participant_ids)
    ]
