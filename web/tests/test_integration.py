"""Exercise the Flask boundary without defining API routes or group permissions."""

import pytest
from flask import session

from web.app import create_app
from web.auth import AccountUnavailable, login_required
from web.tests.preview import DEMO_IDS, preview_app
from web.tests.test_auth import (
    SECRET,
    assert_anonymous,
    assert_redirect,
    csrf_token,
    submit,
)


def test_incomplete_adapter():
    """An object with only a readiness method cannot enable production."""
    with pytest.raises(TypeError, match="Incomplete account"):
        create_app(object(), secret_key=SECRET)


def test_local_identities():
    """Both seeded users have predictable IDs and separate browser sessions."""
    app = preview_app()
    browsers = {}
    for name in DEMO_IDS:
        browser = app.test_client()
        browsers[name] = browser
        assert_redirect(
            submit(browser, "/login", name, f"Local-{name}-only!"), "/account"
        )
    for name, browser in browsers.items():
        with browser.session_transaction() as state:
            assert state["user_id"] == DEMO_IDS[name]
        assert browser.get("/account").status_code == 200


@pytest.mark.parametrize("path", ["/login", "/signup"])
def test_resume_contract(path):
    """A test-only receiving route checks the exact handoff and consumes it once."""
    app = preview_app()

    @app.get("/invite/resume")
    @login_required
    def receive():
        return {
            "reference": session.pop("pending_invite", None),
            "id": session["user_id"],
        }

    client = app.test_client()
    assert_redirect(client.get("/invite/resume"), "/login")
    with client.session_transaction() as state:
        state["pending_invite"] = "ref_ABC-123"
    assert submit(client, "/login", "member", "invalid-password").status_code == 401
    name = "member" if path == "/login" else "new_member"
    result = submit(client, path, name, f"Local-{name}-only!")
    assert_redirect(result, "/invite/resume")
    payload = client.get(result.location).get_json()
    assert payload["reference"] == "ref_ABC-123"
    assert payload["id"] == app.extensions["accounts"].authenticate(
        name, f"Local-{name}-only!"
    )
    assert client.get(result.location).get_json()["reference"] is None


@pytest.mark.parametrize("identity", [False, 0, " ", {"id": "wrong"}])
def test_malformed_identity(identity, monkeypatch):
    """Reject responses that do not contain a usable string ID."""
    app = preview_app()
    monkeypatch.setattr(app.extensions["accounts"], "authenticate", lambda *_: identity)
    browser = app.test_client()
    assert submit(browser, "/login").status_code == 503
    assert_anonymous(browser)


def test_logout_during_outage(monkeypatch):
    """Clear local state even when remote revocation cannot be confirmed."""

    def offline(_token):
        raise AccountUnavailable

    app = preview_app()
    client = app.test_client()
    assert_redirect(
        submit(client, "/login", "member", "Local-member-only!"), "/account"
    )
    with client.session_transaction() as state:
        state["pending_invite"] = "ref"
    previous = client.get_cookie("rib_local_preview", domain="127.0.0.1").value
    monkeypatch.setattr(app.extensions["accounts"], "revoke_session", offline)
    result = client.post("/logout", data={"csrf_token": csrf_token(client, "/account")})
    assert result.status_code == 503
    with client.session_transaction() as state:
        assert "pending_revocation" in state
        assert "user_id" not in state and "session_id" not in state
        assert "pending_invite" not in state
    monkeypatch.undo()
    assert_redirect(
        submit(client, "/login", "member", "Local-member-only!"), "/account"
    )
    client.set_cookie("rib_local_preview", previous, domain="127.0.0.1")
    assert_redirect(client.get("/account"), "/login")


def test_partial_signup_recovery(monkeypatch):
    """A registered user can log in after a session service outage."""
    app = preview_app()
    client = app.test_client()
    with client.session_transaction() as state:
        state["pending_invite"] = "abc"
    with monkeypatch.context() as patch:
        patch.setattr(app.extensions["accounts"], "issue_session", lambda _user: None)
        response = submit(client, "/signup", "newuser")
    assert response.status_code == 503
    assert b"Account created" in response.data
    assert_anonymous(client)
    assert_redirect(submit(client, "/login", "newuser"), "/invite/resume")


def test_external_route(monkeypatch):
    """Other blueprints retain CSRF checks and safe dependency errors."""
    app = preview_app()

    @app.post("/external")
    @login_required
    def external():
        return "ok"

    def offline(*_args):
        raise AccountUnavailable

    client = app.test_client()
    assert_redirect(
        submit(client, "/login", "member", "Local-member-only!"), "/account"
    )
    assert client.post("/external").status_code == 400
    data = {"csrf_token": csrf_token(client, "/account")}
    assert client.post("/external", data=data).status_code == 200
    monkeypatch.setattr(app.extensions["accounts"], "valid_session", offline)
    assert client.post("/external", data=data).status_code == 503


def test_logout_without_adapter():
    """An unavailable adapter cannot confirm revocation."""
    client = create_app(secret_key=SECRET).test_client()
    token = csrf_token(client)
    with client.session_transaction() as state:
        state["session_id"] = "old"
    assert client.post("/logout", data={"csrf_token": token}).status_code == 503
