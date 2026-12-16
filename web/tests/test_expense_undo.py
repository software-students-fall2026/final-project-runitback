"""Undo only a confirmed new expense, with its original signed version."""

import re
from unittest.mock import patch

import pytest
from web.app import create_app
from web.expense_client import ExpenseError
from web.expense_pages import create_expense_pages
from web.tests.test_expense_history import DINNER, GROUP, URL, group_context

BILL = DINNER["expense"]
UNDO = f"{URL}/{BILL['id']}/undo"


@pytest.fixture(name="receipt")
def receipt_fixture():
    """Submit once, then collect the action offered on the redirect."""
    app = create_app()
    app.secret_key = "test-only"
    app.register_blueprint(create_expense_pages(group_context))
    with patch("web.expense_pages.list_expenses", return_value=[BILL]), patch(
        "web.expense_pages.create_expense", return_value=BILL
    ), patch("web.expense_pages.delete_expense") as remove:
        client = app.test_client()
        page = client.get(URL).text
        assert "Undo" not in page
        form = dict(
            re.findall(
                r'name="(key|signature)" value="([^"]+)"', page.split("</form>", 1)[0]
            )
        )
        form.update(
            amount="10", description="Pizza", participant_ids=GROUP["member_ids"]
        )
        page = client.post(URL, data=form, follow_redirects=True).text
        assert "Pizza added" in page and UNDO in page
        notice = page.split("</form>", 1)[0]
        action = dict(
            re.findall(r'name="(expected_version|signature)" value="([^"]+)"', notice)
        )
        yield client, remove, action


def test_undo(receipt):
    """Refreshing history removes the offer. Replay uses the original version."""
    client, remove, form = receipt
    assert "Undo" not in client.get(URL).text
    assert client.post(UNDO, data=form).status_code == 303
    remove.assert_called_once_with(BILL["id"], "dummy", 1)
    remove.side_effect = ExpenseError(404, "expense_not_found")
    assert client.post(UNDO, data=form).status_code == 404


@pytest.mark.parametrize(
    "status,code,text",
    [
        (409, "expense_conflict", "Undo did not remove"),
        (503, "expense_reload_required", "Reload history"),
    ],
)
def test_undo_failure(receipt, status, code, text):
    """A conflict or lost reply does not lead to a retry or a success claim."""
    client, remove, form = receipt
    remove.side_effect = ExpenseError(status, code)
    reply = client.post(UNDO, data=form)
    assert reply.status_code == status and text in reply.text
    assert "Pizza added" not in reply.text
    remove.assert_called_once_with(BILL["id"], "dummy", 1)


def test_tampered_undo(receipt):
    """Reject a different target or version before contacting the API."""
    client, remove, form = receipt
    assert client.post(UNDO, data=dict(form, expected_version="2")).status_code == 409
    assert client.post(UNDO.replace(BILL["id"], "a" * 24), data=form).status_code == 409
    remove.assert_not_called()
