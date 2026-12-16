"""Exercise form validation, saved history and uncertain writes."""

import re
from unittest.mock import patch

import pytest

from web.app import create_app
from web.expense_client import ExpenseError
from web.expense_pages import create_expense_pages
from web.tests.test_expense_history import ACTOR, GROUP, URL, group_context


@pytest.fixture(name="entry")
def entry_fixture():
    """Get a signed form with controlled group membership."""
    app = create_app()
    app.secret_key = "test-only"
    group = group_context(GROUP["id"])
    app.register_blueprint(create_expense_pages(lambda _: group))
    with patch("web.expense_pages.list_expenses", return_value=[]), patch(
        "web.expense_pages.create_expense"
    ) as write:
        client = app.test_client()
        html = client.get(URL).text
        form = dict(re.findall(r'name="(key|signature)" value="([^"]+)"', html))
        form.update(amount="10.01", description=" Pizza ", expense_date="2026-12-16")
        yield client, write, form, group


def test_submit(entry):
    """A refresh after success reads history without another write."""
    client, write, form, _ = entry
    response = client.post(URL, data=dict(form, payer_id="forged", split_type="shares"))
    assert response.status_code == 303 and response.location == URL
    client.get(response.location)
    write.assert_called_once_with(
        GROUP["id"],
        "dummy",
        {
            "amount_cents": 1001,
            "description": "Pizza",
            "payer_id": ACTOR,
            "participant_ids": GROUP["member_ids"],
            "split_type": "equal",
            "expense_date": "2026-12-16",
        },
        form["key"],
    )


@pytest.mark.parametrize(
    "amount,description", [("10.002", "Tea & cake"), ("13.00", "  ")]
)
def test_invalid(entry, amount, description):
    """Keep both fields and the same submission key on a correctable error."""
    client, write, form, _ = entry
    form.update(amount=amount, description=description)
    response = client.post(URL, data=form)
    assert response.status_code == 400
    assert f'value="{amount}"' in response.text and form["key"] in response.text
    assert description.replace("&", "&amp;") in response.text
    assert 'role="alert"' in response.text
    write.assert_not_called()


@pytest.mark.parametrize("status", [400, 409, 503])
def test_api_error(entry, status):
    """Only a known validation failure should offer resubmission."""
    client, write, form, _ = entry
    write.side_effect = ExpenseError(status, "failed")
    response = client.post(URL, data=form)
    assert response.status_code == status
    assert "10.01" in response.text and " Pizza " in response.text
    assert ("Reload history" in response.text) == (status != 400)
    assert ("disabled" in response.text) == (status != 400)
    write.assert_called_once()


def test_changed_membership(entry):
    """Never silently split among different people after a group change."""
    client, write, form, group = entry
    group["member_ids"] = GROUP["member_ids"][:-1]
    assert client.post(URL, data=form).status_code == 409
    write.assert_not_called()


def test_replay(entry):
    """Repeated HTTP submissions carry the same key, fresh forms get a new one."""
    client, write, form, _ = entry
    for _ in range(2):
        client.post(URL, data=form)
    assert [call.args[-1] for call in write.call_args_list] == [form["key"]] * 2
    assert form["key"] not in client.get(URL).text


def test_invalid_signature(entry):
    """A changed key cannot be used to submit or obtain a new signed copy."""
    client, write, form, _ = entry
    response = client.post(URL, data=dict(form, key="forged"))
    assert response.status_code == 409 and 'name="signature" value=""' in response.text
    write.assert_not_called()
