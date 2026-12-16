"""Unit tests for Insights calculations without a Flask request."""

from copy import deepcopy
from unittest.mock import MagicMock

import pytest
from bson import ObjectId

from api.insights import (
    GroupAccessDenied,
    GroupNotFound,
    InvalidPeriod,
    detailed_group_insights,
    expense_date_filter,
    group_insights,
)


class InsightDatabase(dict):
    """Supply a separate Mongo session context for each test database."""

    def __init__(self, collections):
        super().__init__(collections)
        self.client = MagicMock()


class Collection:
    """Small Mongo-like collection double with the queries Insights issues."""

    def __init__(self, documents):
        self.documents = deepcopy(documents)

    def find_one(self, query, **_options):
        """Return the first document whose identifier matches the query."""
        for document in self.documents:
            if document["_id"] == query["_id"]:
                return deepcopy(document)
        return None

    def find(self, query, *, session):
        """Return expenses that match the group and optional date range."""
        assert session is not None
        matches = []
        for document in self.documents:
            if document["group_id"] != query["group_id"]:
                continue
            if (
                query.get("deleted") == {"$ne": True}
                and document.get("deleted") is True
            ):
                continue
            date_range = query.get("expense_date")
            if date_range:
                if "expense_date" not in document:
                    continue
                expense_date = document["expense_date"]
                if expense_date < date_range["$gte"]:
                    continue
                if "$lt" in date_range and expense_date >= date_range["$lt"]:
                    continue
                if "$lte" in date_range and expense_date > date_range["$lte"]:
                    continue
            matches.append(deepcopy(document))
        return matches


def insight_database():
    """Return test-only group and expense data, separate from application code."""
    collections = {
        "groups": Collection(
            [
                {
                    "_id": ObjectId("111111111111111111111111"),
                    "member_ids": ["alex", "bea"],
                },
                {"_id": ObjectId("222222222222222222222222"), "member_ids": ["cam"]},
            ]
        ),
        "expenses": Collection(
            [
                {
                    "group_id": ObjectId("111111111111111111111111"),
                    "expense_date": "2026-01-31",
                    "amount_cents": 100,
                },
                {
                    "group_id": ObjectId("111111111111111111111111"),
                    "expense_date": "2026-02-01",
                    "amount_cents": 250,
                },
                {
                    "group_id": ObjectId("111111111111111111111111"),
                    "expense_date": "2026-12-31",
                    "amount_cents": 650,
                },
                {
                    "group_id": ObjectId("222222222222222222222222"),
                    "expense_date": "2026-02-01",
                    "amount_cents": 999,
                },
            ]
        ),
    }
    return InsightDatabase(collections)


def test_expense_date_filter_handles_month_year_and_all_time():
    """The published filters use exclusive end dates at calendar boundaries."""
    assert expense_date_filter(month="2026-02") == {
        "$gte": "2026-02-01",
        "$lt": "2026-03-01",
    }
    assert expense_date_filter(year="2026") == {
        "$gte": "2026-01-01",
        "$lt": "2027-01-01",
    }
    assert not expense_date_filter()
    assert expense_date_filter(month="9999-12") == {
        "$gte": "9999-12-01",
        "$lte": "9999-12-31",
    }
    assert expense_date_filter(year="9999") == {
        "$gte": "9999-01-01",
        "$lte": "9999-12-31",
    }


@pytest.mark.parametrize(
    ("month", "year"),
    [
        ("", None),
        (None, ""),
        ("2026-02", "2026"),
        ("2026-13", None),
        (None, "0000"),
    ],
)
def test_expense_date_filter_rejects_invalid_periods(month, year):
    """Ambiguous or non-calendar filter values are invalid client input."""
    with pytest.raises(InvalidPeriod):
        expense_date_filter(month=month, year=year)


def test_group_insights_filters_dates_and_excludes_other_groups():
    """Only the caller's group's expenses contribute to every total."""
    database = insight_database()

    assert group_insights(database, ObjectId("111111111111111111111111"), "alex") == {
        "total_cents": 1000,
        "expense_count": 3,
    }
    assert group_insights(
        database, ObjectId("111111111111111111111111"), "alex", month="2026-02"
    ) == {
        "total_cents": 250,
        "expense_count": 1,
    }
    assert group_insights(
        database, ObjectId("111111111111111111111111"), "alex", year="2026"
    ) == {
        "total_cents": 1000,
        "expense_count": 3,
    }


def test_group_insights_rejects_missing_and_unavailable_groups():
    """An actor cannot use Insights to read a group they do not belong to."""
    database = insight_database()

    with pytest.raises(GroupAccessDenied):
        group_insights(database, ObjectId("222222222222222222222222"), "alex")
    with pytest.raises(GroupNotFound):
        group_insights(database, ObjectId("333333333333333333333333"), "alex")


@pytest.mark.parametrize("period", [{}, {"month": "2026-02"}, {"year": "2026"}])
@pytest.mark.parametrize("keep_bill", [True, False])
def test_undo_leaves_insights_unchanged(period, keep_bill):
    """Ignore keyed Undo markers while retaining bills without a deleted flag."""
    database = insight_database()
    bills = database["expenses"].documents
    bills.clear()
    if keep_bill:
        bills.append(
            {
                "group_id": ObjectId("111111111111111111111111"),
                "expense_date": "2026-02-01",
                "amount_cents": 250,
                "payer_id": "alex",
            }
        )
    expected = detailed_group_insights(
        database, ObjectId("111111111111111111111111"), "alex", **period
    )
    marker = {
        "_id": "undone",
        "group_id": ObjectId("111111111111111111111111"),
        "creator_id": "bea",
        "submission_key": "a" * 32,
        "deleted": True,
    }
    bills.append(marker)
    # A deleted document with bill fields must also be excluded from date filters.
    bills.append(
        dict(
            marker,
            _id="prior",
            submission_key="b" * 32,
            amount_cents=999,
            expense_date="2026-02-02",
            payer_id="bea",
        )
    )
    assert group_insights(
        database, ObjectId("111111111111111111111111"), "alex", **period
    ) == {
        "total_cents": 250 if keep_bill else 0,
        "expense_count": int(keep_bill),
    }
    assert (
        detailed_group_insights(
            database, ObjectId("111111111111111111111111"), "alex", **period
        )
        == expected
    )


@pytest.mark.parametrize(
    "filters, buckets, total",
    [
        (
            {"month": "2026-02"},
            [
                {"period": "2026-02-01", "amount_cents": 200},
                {"period": "2026-02-02", "amount_cents": 600},
            ],
            800,
        ),
        (
            {"year": "2026"},
            [
                {"period": "2026-02", "amount_cents": 800},
                {"period": "2026-03", "amount_cents": 500},
            ],
            1300,
        ),
        (
            {},
            [
                {"period": "2026-02", "amount_cents": 800},
                {"period": "2026-03", "amount_cents": 500},
                {"period": "2027-01", "amount_cents": 100},
            ],
            1400,
        ),
    ],
)
def test_insights_chart_buckets_and_totals(filters, buckets, total):
    """Chart grouping and totals must match the selected period."""
    database = insight_database()
    group = ObjectId("111111111111111111111111")
    database["expenses"].documents = [
        {
            "group_id": group,
            "expense_date": date,
            "amount_cents": amount,
            "payer_id": payer,
        }
        for date, amount, payer in [
            ("2026-02-02", 300, "alex"),
            ("2026-02-01", 200, "bea"),
            ("2026-02-02", 300, "bea"),
            ("2026-03-01", 500, "alex"),
            ("2027-01-01", 100, "bea"),
        ]
    ]

    result = detailed_group_insights(database, group, "alex", **filters)

    assert result["total_cents"] == total
    assert result["spending_over_time"] == buckets
    for series in ("spending_over_time", "paid_by_member"):
        assert sum(row["amount_cents"] for row in result[series]) == total


def test_largest_expense_is_independent_of_input_order():
    """Equal amounts use date and identifier as deterministic tie-breakers."""
    database = insight_database()
    group = ObjectId("111111111111111111111111")
    expenses = [
        {
            "group_id": group,
            "id": identifier,
            "expense_date": date,
            "amount_cents": amount,
            "payer_id": "alex",
        }
        for identifier, date, amount in [
            ("a", "2026-02-02", 500),
            ("small", "2026-02-03", 100),
            ("b", "2026-02-02", 500),
            ("z", "2026-02-01", 500),
        ]
    ]

    for order in (expenses, list(reversed(expenses))):
        database["expenses"].documents = order
        result = detailed_group_insights(database, group, "alex")
        assert result["largest_expense"] == {
            "id": "b",
            "description": "",
            "amount_cents": 500,
            "expense_date": "2026-02-02",
        }


def test_personal_share_includes_nonfirst_allocation():
    """The current user's allocation need not appear first."""
    database = insight_database()
    group = ObjectId("111111111111111111111111")
    database["expenses"].documents = [
        {
            "group_id": group,
            "expense_date": "2026-02-01",
            "amount_cents": 900,
            "payer_id": "bea",
            "allocations": [
                {"user_id": "bea", "amount_cents": 600},
                {"user_id": "alex", "amount_cents": 300},
            ],
        }
    ]

    result = detailed_group_insights(database, group, "alex")

    assert result["personal_share_cents"] == 300
    assert result["amount_paid_cents"] == 0
