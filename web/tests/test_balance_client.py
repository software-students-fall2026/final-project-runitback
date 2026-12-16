"""Keep the balances HTTP adapter within its group and API contract."""

from unittest.mock import Mock
from uuid import uuid4

from flask import Flask, current_app
import pytest

from web.balance_client import create_balance_client
from web.tests.balance_preview import BASE, BRIAN, DINNER, PAYMENT, THEO

CREATE = BASE + "/repayments"
CONFIRM = f"/api/repayments/{PAYMENT}/confirm"
BODY = {"payer_id": THEO, "recipient_id": BRIAN, "amount_cents": 1000}


@pytest.fixture(name="http")
def http_fixture(monkeypatch):
    """Never open a socket, even if a validation test fails."""
    http = Mock()
    monkeypatch.setattr("web.balance_client.requests.request", http)
    app = Flask("web")
    app.config["API_URL"] = "https://api.invalid"
    with app.app_context():
        yield http


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "",
        "file:///api",
        "https://user@api.invalid",
        "https://api.invalid?to=other",
        "https://[bad",
    ],
)
def test_bad_origin(http, origin):
    """Missing or malformed configuration has no default endpoint."""
    current_app.config["API_URL"] = origin
    client = create_balance_client("dummy", DINNER)
    assert client("GET", CREATE) == (503, None)
    http.assert_not_called()


@pytest.mark.parametrize("token", [None, "", "dummy token", "dummy\r\nextra: header"])
def test_invalid_bearer(http, token):
    """Only a single server-supplied bearer token can be used."""
    assert create_balance_client(token, DINNER)("GET", CREATE) == (503, None)
    http.assert_not_called()


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "https://other.invalid/api/groups/" + DINNER + "/balances"),
        ("GET", f"/api/groups/{BRIAN}/balances"),
        ("GET", CREATE + "?other=1"),
        ("GET", BASE + "/expenses"),
        ("POST", BASE + "/balances"),
        ("GET", CONFIRM),
        ("POST", "/api/repayments/invalid/confirm"),
        ("POST", CONFIRM + "/extra"),
        ("DELETE", CREATE),
    ],
)
def test_reject_other_requests(http, method, path):
    """Reject other origins, groups, methods and resources before transport."""
    client = create_balance_client("dummy", DINNER)
    assert client(method, path) == (503, None)
    http.assert_not_called()


@pytest.mark.parametrize(
    "body",
    [
        {**BODY, "amount_cents": True},
        {**BODY, "amount_cents": 1.5},
        {**BODY, "amount_cents": 0},
        {**BODY, "actor": THEO},
        {**BODY, "payer_id": "unknown"},
    ],
)
def test_create_payload(http, body):
    """Creates carry just two API IDs and positive integer cents."""
    client = create_balance_client("dummy", DINNER)
    headers = {"Idempotency-Key": str(uuid4())}
    assert client("POST", CREATE, headers=headers, json=body) == (503, None)
    http.assert_not_called()


def test_no_extra_headers_or_confirmation_body(http):
    """Only a create can carry the page-issued key and JSON."""
    client = create_balance_client("dummy", DINNER)
    headers = {"Idempotency-Key": str(uuid4())}
    for bad in (
        None,
        {"Idempotency-Key": "bad"},
        {**headers, "Authorization": "other"},
    ):
        assert client("POST", CREATE, headers=bad, json=BODY) == (503, None)
    assert client("POST", CONFIRM, headers=headers) == (503, None)
    assert client("POST", CONFIRM, json=BODY) == (503, None)
    http.assert_not_called()


def test_invalid_response_and_status(http):
    """A malformed response or unexpected create status cannot confirm anything."""
    client = create_balance_client("dummy", DINNER)
    http.return_value.status_code = 201
    assert client("POST", CONFIRM) == (503, None)
    http.return_value.json.side_effect = ValueError("not JSON")
    assert client("GET", CREATE) == (503, None)
    assert http.call_count == 2
