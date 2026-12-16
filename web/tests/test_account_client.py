"""Account adapter checks using the host's real Flask routes and mocked HTTP."""

from unittest.mock import ANY, Mock, call, patch

from flask import Flask
import pytest
import requests

from web.account_client import AccountClient
from web.auth import AccountService, AccountUnavailable, register_auth

ORIGIN = "https://api.invalid"
USER = f"{1:024x}"
OTHER = f"{2:024x}"
TOKEN = "Ab_-" * 10 + "xyz"
ISSUED = {"user_id": USER, "session_id": TOKEN}
FORM = {"username": "example", "password": " dummy password "}


@pytest.fixture(name="http")
def http_fixture():
    """Intercept requests before any networking."""
    with patch("web.account_client.requests.Session.request", autospec=True) as send:
        yield send


def _response(status, body=None):
    response = Mock(status_code=status)
    response.json.return_value = body
    return response


@pytest.mark.parametrize(
    "route, action, status", [("signup", "register", 201), ("login", "login", 200)]
)
def test_sign_in_and_logout(http, route, action, status):
    """Mihir's routes consume the API session without a second issuance call."""
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY="dummy-signing-key")
    accounts = AccountClient(ORIGIN + "/")
    assert isinstance(accounts, AccountService)
    register_auth(app, accounts)
    browser = app.test_client()
    with browser.session_transaction() as state:
        state["csrf_token"] = "form-token"
    http.side_effect = [_response(status, ISSUED), _response(204)]
    form = {
        **FORM,
        "csrf_token": "form-token",
        "password_confirmation": FORM["password"],
    }
    assert browser.post("/" + route, data=form).location == "/account"
    with browser.session_transaction() as state:
        assert state["user_id"] == USER and state["session_id"] == TOKEN
        csrf = state["csrf_token"]
    assert browser.post("/logout", data={"csrf_token": csrf}).location == "/login"
    with browser.session_transaction() as state:
        assert "session_id" not in state and "user_id" not in state
    assert http.call_args_list == [
        call(
            ANY,
            "POST",
            ORIGIN + "/api/auth/" + action,
            json=FORM,
            headers={},
            timeout=3,
            allow_redirects=False,
        ),
        call(
            ANY,
            "POST",
            ORIGIN + "/api/auth/logout",
            json=None,
            headers={"Authorization": f"Bearer {TOKEN}"},
            timeout=3,
            allow_redirects=False,
        ),
    ]
    assert all(item.args[0].trust_env is False for item in http.call_args_list)


def test_one_time_handoff(http):
    """Neither a supplied ID nor a previous request can mint a session."""
    app = Flask(__name__)
    accounts = AccountClient(ORIGIN)
    http.return_value = _response(200, ISSUED)
    with app.app_context():
        with app.test_request_context():
            assert accounts.authenticate(**FORM) == USER
            assert accounts.issue_session(USER) == TOKEN
            with pytest.raises(AccountUnavailable):
                accounts.issue_session(USER)
            accounts.authenticate(**FORM)
            with pytest.raises(AccountUnavailable):
                accounts.issue_session(OTHER)
            accounts.authenticate(**FORM)
        with app.test_request_context(), pytest.raises(AccountUnavailable):
            accounts.issue_session(USER)
    assert http.call_count == 3


@pytest.mark.parametrize(
    "method, status, code",
    [("authenticate", 401, "invalid_credentials"), ("register", 409, "username_taken")],
)
def test_refusal_clears_previous_exchange(http, method, status, code):
    """An expected rejection returns None without leaving a usable token."""
    accounts = AccountClient(ORIGIN)
    http.side_effect = [_response(200, ISSUED), _response(status, {"error": code})]
    with Flask(__name__).test_request_context():
        accounts.authenticate(**FORM)
        assert getattr(accounts, method)(**FORM) is None
        with pytest.raises(AccountUnavailable):
            accounts.issue_session(USER)


@pytest.mark.parametrize(
    "status, body",
    [
        (200, {**ISSUED, "user_id": "z" * 24}),
        (200, {**ISSUED, "session_id": "a" * 42}),
        (200, {**ISSUED, "session_id": "a" * 42 + "+"}),
        (200, []),
        (302, ISSUED),
        (401, {"error": "unexpected"}),
        (503, {"error": "account_unavailable"}),
    ],
)
def test_bad_exchange(http, status, body):
    """Do not accept malformed sessions or treat outages as bad credentials."""
    accounts = AccountClient(ORIGIN)
    http.return_value = _response(status, body)
    with Flask(__name__).test_request_context():
        with pytest.raises(AccountUnavailable):
            accounts.authenticate(**FORM)
        with pytest.raises(AccountUnavailable):
            accounts.issue_session(USER)


def test_check_session(http):
    """Always check expiry and ownership upstream with the bearer alone."""
    accounts = AccountClient(ORIGIN)
    http.side_effect = [
        _response(200, {"user_id": USER}),
        _response(200, {"user_id": OTHER}),
        _response(401, {"error": "invalid_session"}),
        _response(200, {"user_id": "invalid"}),
    ]
    assert accounts.valid_session(USER, TOKEN)
    assert not accounts.valid_session(USER, TOKEN)
    assert not accounts.valid_session(USER, TOKEN)
    with pytest.raises(AccountUnavailable):
        accounts.valid_session(USER, TOKEN)
    http.assert_called_with(
        ANY,
        "GET",
        ORIGIN + "/api/auth/session",
        json=None,
        headers={"Authorization": f"Bearer {TOKEN}"},
        timeout=3,
        allow_redirects=False,
    )


def test_no_invalid_bearer(http):
    """Reject unsafe input before creating a header."""
    accounts = AccountClient(ORIGIN)
    bad = TOKEN[:-1] + "\n"
    assert not accounts.valid_session(USER, bad)
    with pytest.raises(AccountUnavailable):
        accounts.revoke_session(bad)
    http.assert_not_called()


def test_require_acknowledged_logout(http):
    """A timeout or refusal cannot count as a successful revocation."""
    accounts = AccountClient(ORIGIN)
    http.side_effect = [
        requests.Timeout,
        _response(503, {"error": "account_unavailable"}),
    ]
    for _ in range(2):
        with pytest.raises(AccountUnavailable):
            accounts.revoke_session(TOKEN)
    assert http.call_count == 2


def test_no_retry(http):
    """An uncertain registration triggers exactly one POST."""
    http.side_effect = requests.Timeout
    with Flask(__name__).test_request_context(), pytest.raises(AccountUnavailable):
        AccountClient(ORIGIN).register(**FORM)
    http.assert_called_once()


def test_readiness(http):
    """Only a fresh, positive boolean from the readiness probe means ready."""
    accounts = AccountClient(ORIGIN)
    http.side_effect = [
        _response(200, {"ready": True}),
        _response(503, {"ready": False}),
        _response(200, {"ready": 1}),
    ]
    assert accounts.ready() is True
    assert accounts.ready() is False
    with pytest.raises(AccountUnavailable):
        accounts.ready()
    http.assert_called_with(
        ANY,
        "GET",
        ORIGIN + "/api/ready",
        json=None,
        headers={},
        timeout=3,
        allow_redirects=False,
    )


@pytest.mark.parametrize(
    "url",
    [
        "",
        "file:///api",
        ORIGIN + "/path",
        ORIGIN + "?x",
        "https://user@api.invalid",
        "http://[bad",
    ],
)
def test_reject_non_origin(http, url):
    """The host supplies a single HTTP(S) origin."""
    with pytest.raises(AccountUnavailable):
        AccountClient(url)
    http.assert_not_called()
