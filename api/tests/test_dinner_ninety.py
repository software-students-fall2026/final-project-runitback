"""Verify Insights against the team-plan $90 pizza-and-cab example."""

import json
from copy import deepcopy
from pathlib import Path

from api.insights import group_insights


class Collection:
    """Small Mongo-like collection double for the Insights read queries."""

    def __init__(self, documents):
        self.documents = deepcopy(documents)

    def find_one(self, query):
        """Return a group by identifier."""
        for document in self.documents:
            if document["id"] == query["_id"]:
                return deepcopy(document)
        return None

    def find(self, query):
        """Return expenses for exactly one group and optional date range."""
        return [
            deepcopy(document)
            for document in self.documents
            if document["group_id"] == query["group_id"]
        ]


def load_dinner_ninety():
    """Load the test-only team-plan fixture without touching shared examples."""
    fixture_path = Path(__file__).parent / "fixtures" / "dinner_ninety.json"
    return json.loads(fixture_path.read_text(encoding="utf-8"))


def test_ninety_dollar_dinner_preserves_spending_despite_repayment():
    """Two bills total $90; each member owes $30 and repayment changes no spending."""
    dinner = load_dinner_ninety()
    database = {
        "groups": Collection([dinner["group"]]),
        "expenses": Collection(dinner["expenses"]),
        "repayments": Collection(dinner["repayments"]),
    }

    result = group_insights(database, "dinner", "alex")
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
