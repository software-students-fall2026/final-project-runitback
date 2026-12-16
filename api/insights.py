"""Read-only group spending summaries for the published Insights contract."""

import re
from datetime import date

from bson import ObjectId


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


def group_insights(database, group_id, actor_id, month=None, year=None):
    """Return published summary fields for one authorized group and period."""
    date_filter = expense_date_filter(month, year)
    if isinstance(actor_id, str) and ObjectId.is_valid(actor_id):
        actor_id = ObjectId(actor_id)
    group = database["groups"].find_one({"_id": group_id})
    if group is None:
        raise GroupNotFound
    if actor_id not in group["member_ids"]:
        raise GroupAccessDenied

    query = {"group_id": group_id}
    if date_filter:
        query["expense_date"] = date_filter
    expenses = list(database["expenses"].find(query))
    return {
        "total_cents": sum(expense["amount_cents"] for expense in expenses),
        "expense_count": len(expenses),
    }
