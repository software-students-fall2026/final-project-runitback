"""Exercise form validation, saved history and uncertain writes."""

import re
from unittest.mock import patch

import pytest

from flask import Flask
from web.expense_client import ExpenseError
from web.expense_pages import create_expense_pages
from web.tests.test_expense_history import ACTOR, GROUP, URL, group_context


@pytest.fixture(name="entry")
def entry_fixture():
    """Get a signed form with controlled group membership."""
    app = Flask("web")
    app.secret_key = "test-only"
    group = group_context(GROUP["id"])
    app.register_blueprint(create_expense_pages(lambda _: group))
    with patch("web.expense_pages.list_expenses", return_value=[]), patch(
        "web.expense_pages.create_expense"
    ) as write:
        write.return_value = {"id": "a" * 24, "version": 1}
        client = app.test_client()
        html = client.get(URL).text
        form = dict(re.findall(r'name="(key|signature)" value="([^"]+)"', html))
        form.update(
            payer_id=ACTOR,
            participant_ids=GROUP["member_ids"],
            amount="10.01",
            description=" Pizza ",
            expense_date="2026-12-16",
        )
        yield client, write, form, group


def test_add_expense_from_activity(entry):
    """The add link opens the existing signed form without JavaScript."""
    client, _, _form, _group = entry
    history = client.get(URL).text
    assert f'href="{URL}?add=1"' in history
    assert re.search(r'class="entry expense-editor"[^>]*hidden', history)
    adding = client.get(f"{URL}?add=1").text
    assert not re.search(r'class="entry expense-editor"[^>]*hidden', adding)
    assert re.search(r'class="expense-feed"[^>]*hidden', adding)
    assert 'name="signature" value="' in adding


def test_submit(entry):
    """A refresh after success reads history without another write."""
    client, write, form, _ = entry
    response = client.post(URL, data=form)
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
    form.update(
        payer_id=ACTOR,
        participant_ids=GROUP["member_ids"],
        amount=amount,
        description=description,
    )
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


def test_optional_details(entry):
    """The payer can cover a bill for other people without being a participant."""
    client, write, form, _ = entry
    first, payer, last = GROUP["member_ids"]
    form.update(
        payer_id=payer, participant_ids=[last, first], expense_date="2024-02-29"
    )
    assert client.post(URL, data=form).status_code == 303
    data = write.call_args.args[2]
    assert data["payer_id"] == payer and data["participant_ids"] == [last, first]
    assert data["expense_date"] == "2024-02-29"
    assert data["split_type"] == "equal" and "split_values" not in data


@pytest.mark.parametrize(
    "changes",
    [
        {"participant_ids": []},
        {"participant_ids": [ACTOR, ACTOR]},
        {"participant_ids": ["outsider"]},
        {"payer_id": "outsider"},
        {"expense_date": "2026-02-29"},
        {"expense_date": ""},
    ],
)
def test_invalid_options(entry, changes):
    """Never turn an empty selection into a bill for everyone."""
    client, write, form, _ = entry
    response = client.post(URL, data={**form, **changes})
    assert response.status_code == 400 and "<details open" in response.text
    if changes.get("participant_ids") == []:
        assert "checked" not in response.text
    write.assert_not_called()


@pytest.mark.parametrize(
    "method,values",
    [
        ("equal", None),
        ("exact", [0, 1001]),
        ("percentage", [3333, 6667]),
        ("shares", [2, 1]),
    ],
)
def test_active_split_only(entry, method, values):
    """Hidden inputs never change the units or charge an excluded user."""
    client, write, form, _ = entry
    first, excluded, last = GROUP["member_ids"]
    form.update(participant_ids=[last, first], split_type=method)
    for mode, raw in [
        ("exact", ("0", "10.01")),
        ("percentage", ("33.33", "66.67")),
        ("shares", ("2", "1")),
    ]:
        form[f"{mode}_{first}"], form[f"{mode}_{last}"] = raw
        form[f"{mode}_{excluded}"] = "bad"
    assert client.post(URL, data=form).status_code == 303
    payload = write.call_args.args[2]
    assert payload["split_type"] == method and payload["participant_ids"] == [
        last,
        first,
    ]
    if values is None:
        assert "split_values" not in payload
    else:
        assert payload["split_values"] == dict(zip([first, last], values))
        assert all(isinstance(v, int) for v in payload["split_values"].values())


@pytest.mark.parametrize(
    "method,raw",
    [
        ("unknown", "1"),
        ("exact", "-1"),
        ("exact", ""),
        ("percentage", "100.01"),
        ("shares", "0"),
        ("shares", "1.5"),
        ("shares", str(2**63)),
    ],
)
def test_invalid_split_inputs(entry, method, raw):
    """Do not send incomplete or invalid units to the service."""
    client, write, form, _ = entry
    form.update(participant_ids=[ACTOR], split_type=method)
    form[f"{method}_{ACTOR}"] = raw
    assert client.post(URL, data=form).status_code == 400
    write.assert_not_called()


@pytest.mark.parametrize(
    "mode,message", [("exact", "expense total"), ("percentage", "100%")]
)
def test_split_error_keeps_drafts(entry, mode, message):
    """An API rejection must preserve each independent draft and selection."""
    client, write, form, _ = entry
    first, second, third = GROUP["member_ids"]
    form.update(participant_ids=[first], payer_id=second, split_type=mode)
    form.update(
        {
            f"exact_{first}": "2.57",
            f"percentage_{first}": "23.45",
            f"shares_{third}": "17",
        }
    )
    write.side_effect = ExpenseError(400, "invalid_split_total")
    response = client.post(URL, data=form)
    assert response.status_code == 400 and message in response.text
    for value in ["2.57", "23.45", "17", "2026-12-16", " Pizza ", "10.01", form["key"]]:
        assert f'value="{value}"' in response.text
    assert f'value="{mode}" selected' in response.text
    assert f'value="{second}" selected' in response.text
    assert f'value="{first}" checked' in response.text
    assert f'value="{third}" checked' not in response.text


@pytest.mark.parametrize(
    "mode,values",
    [
        ("exact", ["5", "3", "2"]),
        ("percentage", ["50", "30", "20"]),
        ("shares", ["5", "3", "2"]),
    ],
)
def test_exclude_after_typing(entry, mode, values):
    """Never transfer an excluded value or silently rescale remaining inputs."""
    client, write, form, _ = entry
    first, excluded, last = GROUP["member_ids"]
    form.update(amount="10", split_type=mode, participant_ids=[first, last])
    for uid, value in zip(GROUP["member_ids"], values):
        form[f"{mode}_{uid}"] = value
    if mode != "shares":
        write.side_effect = ExpenseError(400, "invalid_split_total")
    reply = client.post(URL, data=form)
    assert reply.status_code == (303 if mode == "shares" else 400)
    data = write.call_args.args[2]
    assert excluded not in data["participant_ids"]
    scale = {"exact": 100, "percentage": 1000, "shares": 1}[mode]
    assert data["split_values"] == {first: 5 * scale, last: 2 * scale}
