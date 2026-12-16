"""Check signed versioned form edits using controlled history."""

import re
from unittest.mock import patch

import pytest

from web.app import create_app
from web.expense_client import ExpenseError
from web.expense_pages import create_expense_pages
from web.tests.test_expense_history import ACTOR, DINNER, GROUP, URL, group_context

BILL = DINNER["expense"]
EDIT = f"{URL}/{BILL['id']}/edit"


@pytest.fixture(name="editor")
def edit_fixture():
    """Render the actual form before submitting a versioned edit."""
    app = create_app()
    app.secret_key = "test-only"
    app.register_blueprint(create_expense_pages(group_context))
    with patch("web.expense_pages.list_expenses", return_value=[BILL]) as read, patch(
        "web.expense_pages.edit_expense"
    ) as save:
        yield app.test_client(), read, save


def edit_form(client):
    """Use the signature and original version from the rendered bill."""
    html = client.get(EDIT).text
    form = dict(
        re.findall(r'name="(expected_version|signature)" value="([^"]+)"', html)
    )
    form.update(
        amount="11",
        description="Pizza",
        expense_date=BILL["expense_date"],
        participant_ids=GROUP["member_ids"],
        payer_id=ACTOR,
    )
    return form


@pytest.mark.parametrize(
    "mode,values,display",
    [
        ("exact", [234, 333, 433], "2.34"),
        ("shares", [3, 2, 1], "3"),
        ("percentage", [2500, 3500, 4000], "25.00"),
    ],
)
def test_prefill(editor, mode, values, display):
    """Use stored custom inputs and the saved date instead of today's defaults."""
    client, read, _ = editor
    read.return_value = [
        dict(BILL, split_type=mode, split_values=dict(zip(GROUP["member_ids"], values)))
    ]
    html = client.get(EDIT).text
    assert 'value="10.00"' in html and f'value="{display}"' in html
    assert f'value="{mode}" selected' in html and 'value="2026-12-15"' in html
    assert "data-local-today" not in html and "Save changes" in html


def test_edit(editor):
    """Send the displayed version once, ignoring any supplied allocations."""
    client, _, save = editor
    form = edit_form(client)
    reply = client.post(EDIT, data=dict(form, allocations="forged"))
    assert reply.status_code == 303 and reply.location == URL
    save.assert_called_once_with(
        BILL["id"],
        "dummy",
        dict(
            DINNER["expense_request"],
            participant_ids=GROUP["member_ids"],
            amount_cents=1100,
        ),
        1,
    )


def test_stale_edit(editor):
    """A newer version in history cannot silently upgrade the submitted form."""
    client, read, save = editor
    form = edit_form(client)
    read.return_value = [dict(BILL, version=2, amount_cents=1250)]
    save.side_effect = ExpenseError(409, "expense_conflict")
    reply = client.post(EDIT, data=form)
    assert reply.status_code == 409 and "changed since" in reply.text
    assert 'value="11"' in reply.text and "$12.50" in reply.text
    assert 'name="signature" value=""' in reply.text and "disabled" in reply.text
    assert "Reload history" in reply.text
    assert save.call_count == 1 and save.call_args.args[-1] == 1


def test_version_and_target_bound(editor):
    """Changing the browser version or URL cannot retarget a signed edit."""
    client, _, save = editor
    form = edit_form(client)
    assert client.post(EDIT, data=dict(form, expected_version="7")).status_code == 409
    assert client.post(EDIT.replace(BILL["id"], ACTOR), data=form).status_code == 409
    save.assert_not_called()


@pytest.mark.parametrize(
    "changes",
    [
        {"creator_id": "other"},
        {"payer_id": "former"},
        {"participant_ids": [ACTOR, "former"]},
    ],
)
def test_read_only(editor, changes):
    """Former parties and other creators may be viewed but never edited."""
    client, read, save = editor
    read.return_value = [dict(BILL, **changes)]
    assert "Edit expense" not in client.get(URL).text
    assert client.get(EDIT).status_code == 403
    read.return_value = []
    assert client.get(EDIT).status_code == 404
    save.assert_not_called()
