"""Group history uses saved shares, even if the payer has left."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from web.app import create_app
from web.expense_client import ExpenseError
from web.expense_pages import create_expense_pages

DINNER = json.loads(
    (Path(__file__).parents[2] / "tests/dinner.json").read_text(encoding="utf-8")
)
GROUP = DINNER["group"]
ACTOR = GROUP["owner_id"]
URL = f"/groups/{GROUP['id']}/expenses"


def group_context(group_id):
    """Test-only substitute for the account and group adapters."""
    assert group_id == GROUP["id"]
    return {
        **GROUP,
        "user_id": ACTOR,
        "session_id": "dummy",
        "names": {row["id"]: row["username"] for row in DINNER["users"]},
    }


@pytest.fixture(name="history")
def history_fixture():
    """Register the pages only on this test app."""
    app = create_app()
    app.secret_key = "test-only"
    app.register_blueprint(create_expense_pages(group_context))
    with patch("web.expense_pages.list_expenses") as read:
        yield app.test_client(), read


def test_history(history):
    """Show stored shares without recalculating or trusting HTML."""
    client, read = history
    bill = DINNER["expense"]
    read.return_value = [
        bill,
        dict(
            bill,
            description="<script>bad()</script>",
            payer_id="former",
            allocations=bill["allocations"][1:],
        ),
    ]
    page = client.get(URL).text
    read.assert_called_once_with(GROUP["id"], "dummy")
    assert "Pizza" in page and "$10.00" in page and "Your share $3.34" in page
    assert "You paid" in page and "Former member paid" in page
    assert "Not included" in page and "&lt;script&gt;" in page


def test_empty_and_unavailable(history):
    """A failed read is never an empty list."""
    client, read = history
    read.return_value = []
    assert "No expenses yet" in client.get(URL).text
    read.side_effect = ExpenseError(503, "service_unavailable")
    response = client.get(URL)
    assert response.status_code == 503 and "No expenses yet" not in response.text


def test_disabled():
    """No unauthenticated production path."""
    assert create_app().test_client().get(URL).status_code == 404


def test_saved_breakdown(history):
    """Render historical pennies exactly as stored, including a former member."""
    client, read = history
    bill = DINNER["expense"]
    rows = [
        dict(row, amount_cents=cents)
        for row, cents in zip(bill["allocations"], [333, 333, 334])
    ]
    rows[2]["user_id"] = "former"
    read.return_value = [dict(bill, allocations=rows)]
    page = client.get(URL).text
    assert "Equal split" in page and "Your share $3.33" in page
    assert "<dt>Former member</dt>" in page and "<dd>$3.34</dd>" in page
    assert page.count("<dd>$3.33</dd>") == 2
    read.assert_called_once()
