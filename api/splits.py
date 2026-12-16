"""Allocate expenses in integer cents without changing the caller's inputs."""

import re


def _is_integer(value):
    """Python booleans are integers, but cannot represent expense inputs."""
    return isinstance(value, int) and not isinstance(value, bool)


def validate_expense(amount_cents, participant_ids):
    """Require positive cents and distinct, canonical user IDs."""
    if not _is_integer(amount_cents) or amount_cents <= 0:
        raise ValueError("invalid_amount")
    if not isinstance(participant_ids, list) or not participant_ids:
        raise ValueError("invalid_participants")
    for user_id in participant_ids:
        if not isinstance(user_id, str) or not re.fullmatch("[a-f0-9]{24}", user_id):
            raise ValueError("invalid_participants")
    if len(set(participant_ids)) != len(participant_ids):
        raise ValueError("duplicate_participant")
