"""Check transport boundaries with a dummy session and no live server."""

from unittest.mock import patch

import pytest
import requests

from web.app import create_app
from web.expense_client import ExpenseError, create_expense, edit_expense, list_expenses

GROUP = "a" * 24
KEY = "b" * 32


@pytest.fixture(name="send")
def request_mock(monkeypatch):
    """Use the configured service address."""
    monkeypatch.setenv("API_URL", "http://api:8080/")
    with create_app().app_context(), patch(
        "web.expense_client.requests.request"
    ) as send:
        yield send


def test_read(send):
    """Only send credentials to the configured host."""
    send.return_value.status_code = 200
    send.return_value.json.return_value = []
    assert list_expenses(GROUP, "dummy") == []
    send.assert_called_once_with(
        "GET",
        f"http://api:8080/api/groups/{GROUP}/expenses",
        headers={"Authorization": "Bearer dummy"},
        json=None,
        timeout=3,
        allow_redirects=False,
    )
    with pytest.raises(ExpenseError):
        list_expenses("../other", "dummy")
    assert send.call_count == 1


def test_write(send):
    """Carry the submission key and the JSON body separately."""
    send.return_value.status_code = 201
    send.return_value.json.return_value = {"id": "saved"}
    data = {"amount_cents": 31}
    assert create_expense(GROUP, "dummy", data, KEY) == {"id": "saved"}
    assert send.call_args.args[0] == "POST"
    assert send.call_args.kwargs["json"] == data
    assert send.call_args.kwargs["headers"] == {
        "Authorization": "Bearer dummy",
        "Idempotency-Key": KEY,
    }


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409])
def test_refusal(send, status):
    """Preserve the status so the form can distinguish a validation error."""
    send.return_value.status_code = status
    send.return_value.json.return_value = {"error": "refused"}
    with pytest.raises(ExpenseError, match="refused") as error:
        create_expense(GROUP, "dummy", {}, KEY)
    assert error.value.status == status


@pytest.mark.parametrize("failure", [requests.Timeout, requests.ConnectionError, None])
def test_uncertain(send, failure):
    """Timeouts, network failures and malformed responses never trigger a retry."""
    send.side_effect = failure
    send.return_value.status_code = 201
    send.return_value.json.return_value = {}
    with pytest.raises(ExpenseError, match="expense_reload_required"):
        create_expense(GROUP, "dummy", {}, KEY)
    send.assert_called_once()
    with pytest.raises(ExpenseError, match="service_unavailable"):
        list_expenses(GROUP, "dummy")


def test_invalid_json(send):
    """A proxy error page gives no evidence that the write failed."""
    send.return_value.status_code = 502
    send.return_value.json.side_effect = requests.JSONDecodeError("bad response", "", 0)
    with pytest.raises(ExpenseError, match="expense_reload_required"):
        create_expense(GROUP, "dummy", {}, KEY)
    send.assert_called_once()


def test_versioned_patch(send):
    """Only the displayed version may be edited."""
    send.return_value.status_code = 200
    send.return_value.json.return_value = {"id": GROUP, "version": 3}
    assert edit_expense(GROUP, "dummy", {"amount_cents": 123}, 2)["version"] == 3
    assert send.call_args.args == ("PATCH", f"http://api:8080/api/expenses/{GROUP}")
    assert send.call_args.kwargs["json"] == {"amount_cents": 123, "expected_version": 2}
    assert "Idempotency-Key" not in send.call_args.kwargs["headers"]
