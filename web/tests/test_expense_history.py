"""Group history uses saved shares, even if the payer has left."""

import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from flask import Flask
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
    app = Flask("web")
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


def test_login_required():
    """No unauthenticated production path."""
    assert (
        create_app(secret_key="route-test").test_client().get(URL).location == "/login"
    )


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


def test_delete_permissions(history):
    """A different creator or a departed party makes history read-only."""
    client, read = history
    bill = DINNER["expense"]
    read.return_value = [
        dict(bill, creator_id=GROUP["member_ids"][1]),
        dict(bill, payer_id="former"),
        dict(bill, participant_ids=["former"]),
    ]
    assert "Confirm deletion" not in client.get(URL).text


def test_delete_target(history):
    """Similar bills cannot exchange actions, versions or signatures."""
    client, read = history
    bill = dict(DINNER["expense"], version=3)
    other = dict(bill, id="a" * 24)
    read.return_value = [other, bill]
    target = f"{URL}/{bill['id']}"
    page = client.get(URL).text
    confirm = page.split(f'action="{target}/delete"')[1].split("</form>")[0]
    assert (
        "Pizza" in confirm and "$10.00" in confirm and bill["expense_date"] in confirm
    )
    form = dict(
        re.findall(r'name="(expected_version|signature)" value="([^"]+)"', confirm)
    )
    with patch("web.expense_pages.delete_expense") as remove:
        assert client.get(target + "/delete").status_code == 405
        assert client.post(f"{URL}/{other['id']}/delete", data=form).status_code == 409
        assert client.post(target + "/undo", data=form).status_code == 409
        assert (
            client.post(
                target + "/delete", data=dict(form, expected_version="4")
            ).status_code
            == 409
        )
        remove.assert_not_called()
        assert client.post(target + "/delete", data=form).status_code == 303
        remove.assert_called_once_with(bill["id"], "dummy", 3)


@pytest.mark.parametrize(
    "status,code,message",
    [
        (409, "expense_conflict", "wasn’t deleted"),
        (403, "expense_read_only", "no longer available"),
        (404, "expense_not_found", "no longer available"),
        (503, "expense_reload_required", "Couldn’t confirm"),
    ],
)
def test_failed_delete(history, status, code, message):
    """No new confirmation or retry until the user reloads history."""
    client, read = history
    bill = DINNER["expense"]
    read.return_value = [bill]
    target = f"{URL}/{bill['id']}/delete"
    confirm = client.get(URL).text.split(f'action="{target}"')[1].split("</form>")[0]
    form = dict(
        re.findall(r'name="(expected_version|signature)" value="([^"]+)"', confirm)
    )
    with patch(
        "web.expense_pages.delete_expense", side_effect=ExpenseError(status, code)
    ) as remove:
        response = client.post(target, data=form)
        remove.assert_called_once_with(bill["id"], "dummy", 1)
        assert response.status_code == status and message in response.text
        assert (
            "Reload history" in response.text
            and "Confirm deletion" not in response.text
            and "Add expense" not in response.text
        )
