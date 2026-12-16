"""Derive net balances from saved expenses and confirmed repayments."""

from collections import defaultdict


def _cents(value, minimum=1):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError("invalid_amount")
    return value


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

    for payment in repayments:
        if str(payment["group_id"]) != str(group_id):
            raise ValueError("wrong_group")
        if payment["status"] == "pending":
            continue
        if payment["status"] != "confirmed":
            raise ValueError("invalid_repayment_status")
        amount = _cents(payment["amount_cents"])
        balances[str(payment["payer_id"])] += amount
        balances[str(payment["recipient_id"])] -= amount

    return [
        {"user_id": uid, "balance_cents": balances[uid]} for uid in sorted(balances)
    ]
