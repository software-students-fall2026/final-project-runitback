"""Verify Insights against the team-plan $90 pizza-and-cab example."""

import json
from copy import deepcopy
from pathlib import Path

from bson import ObjectId

from api.insights import detailed_group_insights, group_insights
from api.tests.test_insights_calculations import InsightDatabase


class Collection:
    """Small Mongo-like collection double for the Insights read queries."""

    def __init__(self, documents):
        self.documents = deepcopy(documents)

    def find_one(self, query, **_options):
        """Return a group by identifier."""
        for document in self.documents:
            if document["id"] == query["_id"]:
                return deepcopy(document)
        return None

    def find(self, query, *, session):
        """Return expenses for exactly one group and optional date range."""
        assert session is not None
        return [
            deepcopy(document)
            for document in self.documents
            if document["group_id"] == query["group_id"]
        ]


def load_dinner_ninety():
    """Load the test-only team-plan fixture without touching shared examples."""
    fixture_path = Path(__file__).parent / "fixtures" / "dinner_ninety.json"
    dinner = json.loads(fixture_path.read_text(encoding="utf-8"))
    group_id = ObjectId("111111111111111111111111")
    dinner["group"]["id"] = group_id
    for expense in dinner["expenses"]:
        if expense["group_id"] == "dinner":
            expense["group_id"] = group_id
    return dinner


def test_ninety_dollar_dinner_preserves_spending_despite_repayment():
    """Two bills total $90; each member owes $30 and repayment changes no spending."""
    dinner = load_dinner_ninety()
    database = {
        "groups": Collection([dinner["group"]]),
        "expenses": Collection(dinner["expenses"]),
        "repayments": Collection(dinner["repayments"]),
    }

    result = group_insights(InsightDatabase(database), dinner["group"]["id"], "alex")
    shares = {
        user["id"]: sum(
            allocation["amount_cents"]
            for expense in dinner["expenses"]
            for allocation in expense["allocations"]
            if allocation["user_id"] == user["id"]
        )
        for user in dinner["users"]
    }

    assert result == {"total_cents": 9000, "expense_count": 2}
    assert shares == {"alex": 3000, "bea": 3000, "cam": 3000}
    assert dinner["repayments"][0]["status"] == "confirmed"
    assert dinner["repayments"][0]["amount_cents"] == 3000


def test_detailed_ninety_dollar_dinner_returns_metrics_and_charts():
    """Proposed fields derive only from expenses and retain all base fields."""
    dinner = load_dinner_ninety()
    database = {
        "groups": Collection([dinner["group"]]),
        "expenses": Collection(dinner["expenses"]),
    }

    result = detailed_group_insights(
        InsightDatabase(database), dinner["group"]["id"], "alex"
    )

    assert result["total_cents"] == 9000
    assert result["expense_count"] == 2
    assert result["group_spending_cents"] == 9000
    assert result["personal_share_cents"] == 3000
    assert result["amount_paid_cents"] == 6000
    assert result["largest_expense"]["description"] == "Pizza"
    assert result["spending_over_time"] == [{"period": "2026-12", "amount_cents": 9000}]
    assert result["paid_by_member"] == [
        {"user_id": "alex", "amount_cents": 6000},
        {"user_id": "bea", "amount_cents": 3000},
        {"user_id": "cam", "amount_cents": 0},
    ]
