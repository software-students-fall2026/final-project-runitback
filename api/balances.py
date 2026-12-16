"""Derive net balances from saved expenses and confirmed repayments."""

import re
from collections import defaultdict

from bson import ObjectId


def _cents(value, minimum=1):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError("invalid_amount")
    return value


def _repayment_id(payment):
    """Require one unambiguous ObjectId across storage and JSON fields."""
    ids = set()
    for field in ("_id", "id"):
        if field not in payment:
            continue
        value = payment[field]
        if isinstance(value, ObjectId):
            value = str(value)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{24}", value):
            raise ValueError("invalid_repayment_id")
        ids.add(value.lower())
    if len(ids) != 1:
        raise ValueError("invalid_repayment_id")
    return ids.pop()


def _confirmed_payments(group_id, repayments):
    """Count a saved transfer once, whether its ID came from MongoDB or JSON."""
    seen = {}
    for payment in repayments:
        if str(payment["group_id"]) != str(group_id):
            raise ValueError("wrong_group")
        if payment["status"] == "pending":
            continue
        if payment["status"] != "confirmed":
            raise ValueError("invalid_repayment_status")

        key = _repayment_id(payment)
        transfer = (
            str(payment["payer_id"]),
            str(payment["recipient_id"]),
            _cents(payment["amount_cents"]),
        )
        if key in seen:
            if seen[key] != transfer:
                raise ValueError("conflicting_repayment")
            continue
        seen[key] = transfer
        yield transfer


def calculate_balances(group_id, member_ids, expenses, repayments):
    """Return integer cents by user ID. Positive means the group owes that user."""
    balances = defaultdict(int)
    for member in member_ids:
        balances[str(member)] = 0

    for expense in expenses:
        if str(expense["group_id"]) != str(group_id):
            raise ValueError("wrong_group")
        if expense.get("deleted") is True:
            continue
        amount = _cents(expense["amount_cents"])
        balances[str(expense["payer_id"])] += amount
        allocated = 0
        for row in expense["allocations"]:
            share = _cents(row["amount_cents"], minimum=0)
            balances[str(row["user_id"])] -= share
            allocated += share
        if allocated != amount:
            raise ValueError("invalid_split_total")

    for payer, recipient, amount in _confirmed_payments(group_id, repayments):
        balances[payer] += amount
        balances[recipient] -= amount

    return [
        {"user_id": uid, "balance_cents": balances[uid]} for uid in sorted(balances)
    ]
