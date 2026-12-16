"""Read-only group spending summaries for the published Insights contract."""

import re
from datetime import date

from bson import ObjectId

from api.expense_store import active_expense_query


class InvalidPeriod(ValueError):
    """Raised when the mutually exclusive period query is invalid."""


class GroupNotFound(LookupError):
    """Raised when an Insights request names no stored group."""


class GroupAccessDenied(PermissionError):
    """Raised when the current actor is not a group member."""


def expense_date_filter(month=None, year=None):
    """Build an inclusive/exclusive ISO-date range for an Insights period."""
    if month == "" or year == "":
        raise InvalidPeriod("empty period filters are invalid")
    if month and year:
        raise InvalidPeriod("month and year cannot be combined")
    if month:
        if not re.fullmatch(r"\d{4}-\d{2}", month):
            raise InvalidPeriod("month must use YYYY-MM")
        try:
            start = date.fromisoformat(f"{month}-01")
        except ValueError as error:
            raise InvalidPeriod("month must use YYYY-MM") from error
        if start.year == 9999 and start.month == 12:
            return {"$gte": start.isoformat(), "$lte": "9999-12-31"}
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    elif year:
        if not re.fullmatch(r"\d{4}", year):
            raise InvalidPeriod("year must use YYYY")
        try:
            start = date(int(year), 1, 1)
        except ValueError as error:
            raise InvalidPeriod("year must use YYYY") from error
        if start.year == 9999:
            return {"$gte": start.isoformat(), "$lte": "9999-12-31"}
        end = date(start.year + 1, 1, 1)
    else:
        return {}
    return {"$gte": start.isoformat(), "$lt": end.isoformat()}


def _authorized_group(database, group_id, actor_id, *, session=None):
    """Return the group only while the actor is a member."""
    group = database["groups"].find_one({"_id": group_id}, session=session)
    if group is None:
        raise GroupNotFound
    if actor_id not in group["member_ids"]:
        raise GroupAccessDenied
    return group


def _authorized_expenses(database, group_id, actor_id, month=None, year=None):
    """Return the authorized group and its expenses for one requested period."""
    date_filter = expense_date_filter(month, year)
    if isinstance(actor_id, str) and ObjectId.is_valid(actor_id):
        actor_id = ObjectId(actor_id)
    query = active_expense_query(group_id)
    if date_filter:
        query["expense_date"] = date_filter
    with database.client.start_session(snapshot=True) as session:
        group = _authorized_group(database, group_id, actor_id, session=session)
        expenses = list(database["expenses"].find(query, session=session))
    # Check current access, but calculate totals from the original snapshot.
    _authorized_group(database, group_id, actor_id)
    return group, expenses


def group_insights(database, group_id, actor_id, month=None, year=None):
    """Return the original published summary fields for one authorized group."""
    _, expenses = _authorized_expenses(database, group_id, actor_id, month, year)
    return {
        "total_cents": sum(expense["amount_cents"] for expense in expenses),
        "expense_count": len(expenses),
    }


def detailed_group_insights(database, group_id, actor_id, month=None, year=None):
    """Return additive metrics and chart series proposed for the Insights API."""
    group, expenses = _authorized_expenses(database, group_id, actor_id, month, year)
    summary = {
        "total_cents": sum(expense["amount_cents"] for expense in expenses),
        "expense_count": len(expenses),
    }
    if isinstance(actor_id, str) and ObjectId.is_valid(actor_id):
        actor_id = ObjectId(actor_id)

    metrics = _metric_totals(group, expenses, actor_id, month)
    largest_expense = _largest_expense(expenses)
    return {**summary, **metrics, "largest_expense": largest_expense}


def _metric_totals(group, expenses, actor_id, month):
    """Calculate member totals and period buckets from authorized expenses."""
    paid_by_member = {member_id: 0 for member_id in group["member_ids"]}
    spending_over_time = {}
    personal_share_cents, amount_paid_cents = 0, 0
    for expense in expenses:
        amount_cents = expense["amount_cents"]
        payer_id = expense["payer_id"]
        paid_by_member[payer_id] = paid_by_member.get(payer_id, 0) + amount_cents
        if payer_id == actor_id:
            amount_paid_cents += amount_cents
        for allocation in expense.get("allocations", []):
            if allocation["user_id"] == actor_id:
                personal_share_cents += allocation["amount_cents"]
        bucket = expense["expense_date"] if month else expense["expense_date"][:7]
        spending_over_time[bucket] = spending_over_time.get(bucket, 0) + amount_cents
    return {
        "group_spending_cents": sum(expense["amount_cents"] for expense in expenses),
        "personal_share_cents": personal_share_cents,
        "amount_paid_cents": amount_paid_cents,
        "spending_over_time": [
            {"period": period, "amount_cents": amount_cents}
            for period, amount_cents in sorted(spending_over_time.items())
        ],
        "paid_by_member": [
            {"user_id": str(user_id), "amount_cents": amount_cents}
            for user_id, amount_cents in sorted(
                paid_by_member.items(), key=lambda item: str(item[0])
            )
        ],
    }


def _largest_expense(expenses):
    """Return one deterministic, JSON-ready largest expense or no expense."""
    largest = max(
        expenses,
        key=lambda expense: (
            expense["amount_cents"],
            expense["expense_date"],
            str(expense.get("id", expense.get("_id", ""))),
        ),
        default=None,
    )
    if largest is not None:
        return {
            "id": str(largest.get("id", largest.get("_id", ""))),
            "description": largest.get("description", ""),
            "amount_cents": largest["amount_cents"],
            "expense_date": largest["expense_date"],
        }
    return None
