"""Group pages and invitations with a controlled login and API."""

import json
from functools import wraps
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests
from flask import redirect, session

from web.app import create_app
from web.group_pages import create_group_pages

DINNER = json.loads(
    (Path(__file__).parents[2] / "tests/dinner.json").read_text(encoding="utf-8")
)
CODE = "ABCDEFGH23"
GROUP = {**DINNER["group"], "members": DINNER["users"], "invite_code": CODE}


def login_required(view):
    """Test-only substitute for the account decorator."""

    @wraps(view)
    def protected(*args, **kwargs):
        return view(*args, **kwargs) if session.get("user_id") else redirect("/login")

    return protected


@pytest.fixture(name="client")
def client_fixture():
    """Register the pages only on this test app."""
    app = create_app()
    app.secret_key = "test-only"
    app.register_blueprint(create_group_pages(login_required))
    return app.test_client()


@pytest.fixture(name="api")
def api_fixture():
    """Replace the HTTP call to the API."""
    with patch("web.group_client.requests.request") as call:
        yield call


def reply(status, body):
    """Build an API response."""
    return Mock(status_code=status, json=Mock(return_value=body))


def sign_in(client, **extra):
    """Set the session that the account feature issues."""
    with client.session_transaction() as state:
        state.update(user_id=GROUP["owner_id"], session_id="dummy", csrf_token="form")
        state.update(extra)


def pending(client):
    """Read the saved invite."""
    with client.session_transaction() as state:
        return state.get("pending_invite")


def test_list(client, api):
    """Show members, the code and a full link, and escape names."""
    sign_in(client)
    api.return_value = reply(200, [GROUP, {**GROUP, "name": "<script>bad()</script>"}])
    response = client.get("/groups")
    assert response.headers["Cache-Control"] == "no-store"
    assert api.call_args.kwargs["headers"] == {"Authorization": "Bearer dummy"}
    page = response.text
    assert "Dinner" in page and "cam" in page and "&lt;script&gt;" in page
    assert f"http://localhost/invite/{CODE}" in page
    assert 'name="csrf_token" value="form"' in page


def test_create(client, api):
    """Redirect after success so that a reload doesn't create another group."""
    sign_in(client)
    api.return_value = reply(201, GROUP)
    response = client.post("/groups", data={"name": "Dinner"})
    assert (response.status_code, response.location) == (303, "/groups")
    assert api.call_args.args[0] == "POST"
    assert api.call_args.kwargs["json"] == {"name": "Dinner"}


def test_create_failures(client, api):
    """Keep the typed name and distinguish bad input from an unknown outcome."""
    sign_in(client)
    api.side_effect = [reply(400, {"error": "invalid_name"}), reply(200, [])]
    response = client.post("/groups", data={"name": "Too long"})
    assert response.status_code == 400 and "1–60" in response.text
    assert 'value="Too long"' in response.text
    api.side_effect = requests.Timeout
    response = client.post("/groups", data={"name": "Trip"})
    assert response.status_code == 503 and "Couldn’t confirm" in response.text


def test_outage_is_not_an_empty_list(client, api):
    """Never tell a member they have no groups when the API failed."""
    sign_in(client)
    for failure in (requests.ConnectionError, [reply(500, {})]):
        api.side_effect = failure
        response = client.get("/groups")
        assert response.status_code == 503
        assert "unavailable" in response.text and "not in any" not in response.text


@pytest.mark.parametrize("path", [f"/invite/{CODE}", f"/invite?code=+{CODE.lower()}+"])
def test_invite_survives_signup(client, api, path):
    """Links and typed codes wait for an account, then join after confirmation."""
    response = client.get(path)
    assert response.location == "/signup" and pending(client) == CODE
    sign_in(client)
    page = client.get("/invite/resume")
    assert CODE in page.text and "Join group" in page.text
    api.assert_not_called()
    api.return_value = reply(200, GROUP)
    joined = client.post("/invite/resume")
    assert (joined.status_code, joined.location) == (303, "/groups")
    assert api.call_args.kwargs["json"] == {"invite_code": CODE}
    assert pending(client) is None


def test_signed_in_invite(client):
    """Members skip signup."""
    sign_in(client)
    assert client.get(f"/invite/{CODE}").location == "/invite/resume"


def test_join_failures(client, api):
    """Keep the invite through an outage and drop it when nothing matches."""
    sign_in(client, pending_invite=CODE)
    api.side_effect = requests.Timeout
    assert client.post("/invite/resume").status_code == 503
    assert pending(client) == CODE
    api.side_effect = [reply(404, {"error": "invite_not_found"})]
    response = client.post("/invite/resume")
    assert response.status_code == 404 and "No group uses" in response.text
    assert pending(client) is None
    assert client.get("/invite/resume").location == "/invite"


def test_invalid_invite(client):
    """Reject implausible codes without replacing a saved one."""
    client.get(f"/invite/{CODE}")
    for path in ("/invite/short", "/invite?code=", "/invite?code=%3Cscript%3E"):
        response = client.get(path)
        assert response.status_code == 400 and "<script>" not in response.text
    assert pending(client) == CODE
    assert client.get("/invite").status_code == 200


def test_sign_in_required(client, api):
    """Signed-out visitors and revoked sessions go to login."""
    for path in ("/groups", "/invite/resume"):
        assert client.get(path).location == "/login"
        assert client.post(path).location == "/login"
    api.assert_not_called()
    sign_in(client, pending_invite=CODE)
    api.return_value = reply(401, {"error": "invalid_session"})
    assert client.get("/groups").location == "/login"
    for path in ("/groups", "/invite/resume"):
        assert client.post(path).location == "/login"
    assert pending(client) == CODE
