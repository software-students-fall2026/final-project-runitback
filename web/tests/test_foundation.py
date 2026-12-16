"""Compatibility checks for mounting auth on a team-owned Flask app."""

import secrets

import pytest
from flask import Flask, url_for

from web.auth import register_auth
from web.tests.accounts import MemoryAccounts
from web.tests.test_auth import assert_redirect, submit


def make_host():
    """Supply a host using the web package templates and its own home route."""
    app = Flask("web")
    app.config.update(
        SECRET_KEY=secrets.token_hex(32),
        SESSION_COOKIE_NAME="team_session",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_SAMESITE="Strict",
        API_URL="http://api.invalid",
        TESTING=True,
    )

    @app.get("/")
    def index():
        return "host homepage"

    return app


def test_preserve_host():
    """The host keeps its URL map, configuration and unrelated extensions."""
    app = make_host()
    marker = object()
    app.extensions["other"] = marker
    original = dict(app.config)
    register_auth(app, MemoryAccounts())
    assert dict(app.config) == original
    assert app.extensions["other"] is marker
    assert [r.endpoint for r in app.url_map.iter_rules() if r.rule == "/"] == ["index"]
    with app.test_request_context():
        assert url_for("index") == "/"
    client = app.test_client()
    assert client.get("/").data == b"host homepage"
    assert b'href="/"' in client.get("/login").data
    assert_redirect(submit(client, "/signup"), "/account")
    assert client.get_cookie("team_session").secure
    assert client.get("/account").status_code == 200
    assert client.get("/").data == b"host homepage"


def test_independent_hosts():
    """A missing account adapter must not change another app or the homepage."""
    first, second = make_host(), make_host()
    register_auth(first, MemoryAccounts())
    register_auth(second)
    assert first.test_client().get("/ready").status_code == 200
    client = second.test_client()
    assert client.get("/ready").status_code == 503
    assert submit(client, "/login").status_code == 503
    assert client.get("/health").get_json() == {"status": "ok"}
    assert client.get("/").data == b"host homepage"


@pytest.mark.parametrize(
    "path", ["/login", "/logout", "/signup", "/account", "/health", "/ready"]
)
def test_host_collision(path):
    """Refuse duplicate paths before modifying the host."""
    app = make_host()
    app.add_url_rule(path, "existing", lambda: "original")
    with pytest.raises(RuntimeError, match="conflicts"):
        register_auth(app)
    assert "accounts" not in app.extensions
    assert app.test_client().get(path).data == b"original"


def test_duplicate_registration():
    """Never swap a host's account store under an active blueprint."""
    app = make_host()
    original = MemoryAccounts()
    register_auth(app, original)
    with pytest.raises(RuntimeError, match="already registered"):
        register_auth(app, MemoryAccounts())
    assert app.extensions["accounts"] is original


def test_unconfigured_host():
    """A host without a signing key remains usable without account routes."""
    app = make_host()
    app.secret_key = None
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        register_auth(app)
    client = app.test_client()
    assert client.get("/").status_code == 200
    assert client.get("/login").status_code == 404
