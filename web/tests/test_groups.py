"""Group pages and invitations with a controlled login and API."""

import json
import re
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from web.app import create_app
from web.auth import AccountService

DINNER = json.loads(
    (Path(__file__).parents[2] / "tests/dinner.json").read_text(encoding="utf-8")
)
CODE = "ABCDEFGH23"
FORM = {"csrf_token": "form"}
JOIN = {**FORM, "code": CODE}
GROUP = {**DINNER["group"], "members": DINNER["users"], "invite_code": CODE}


@pytest.fixture(name="client")
def client_fixture():
    """Use the real app and login check with a controlled account service."""
    accounts = Mock(spec=AccountService)
    accounts.valid_session.return_value = True
    app = create_app(accounts, secret_key="groups-test")
    app.config["SESSION_COOKIE_SECURE"] = False
    return app.test_client()


@pytest.fixture(name="api")
def api_fixture():
    """Replace the HTTP call to the API."""
    with patch("web.group_client.requests.Session") as http:
        yield http.return_value.__enter__.return_value.request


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
    response = client.post("/groups", data={**FORM, "name": "Dinner"})
    assert (response.status_code, response.location) == (303, "/groups")
    assert api.call_args.args[0] == "POST"
    assert api.call_args.kwargs["json"] == {"name": "Dinner"}


def test_create_failures(client, api):
    """Keep the typed name and distinguish bad input from an unknown outcome."""
    sign_in(client)
    api.side_effect = [reply(400, {"error": "invalid_name"}), reply(200, [])]
    response = client.post("/groups", data={**FORM, "name": "Too long"})
    assert response.status_code == 400 and "1–60" in response.text
    assert 'value="Too long"' in response.text
    api.side_effect = requests.Timeout
    response = client.post("/groups", data={**FORM, "name": "Trip"})
    assert response.status_code == 503 and "Couldn’t confirm" in response.text


def test_rename(client, api):
    """Send only the new name for the chosen group, then reload the list."""
    sign_in(client)
    api.return_value = reply(200, [GROUP])
    path = f"/groups/{GROUP['id']}/name"
    assert f'action="{path}"' in client.get("/groups").text
    api.return_value = reply(200, GROUP)
    response = client.post(path, data={**FORM, "name": "Friday dinner"})
    assert (response.status_code, response.location) == (303, "/groups")
    assert api.call_args.args[0] == "PATCH"
    assert api.call_args.args[1].endswith(f"/api/groups/{GROUP['id']}")
    assert api.call_args.kwargs["json"] == {"name": "Friday dinner"}


def test_rename_failures(client, api):
    """Explain each refusal above the list without filling in the create form."""
    sign_in(client)
    path = f"/groups/{GROUP['id']}/name"
    for failure, status, message in (
        (reply(400, {"error": "invalid_name"}), 400, "1–60"),
        (reply(403, {"error": "forbidden"}), 403, "not in that group"),
        (requests.Timeout(), 503, "Couldn’t confirm the new name"),
    ):
        api.side_effect = [failure, reply(200, [GROUP])]
        response = client.post(path, data={**FORM, "name": "Typed name"})
        assert response.status_code == status and message in response.text
        assert "Typed name" not in response.text and "Dinner" in response.text
    api.reset_mock(side_effect=True)
    bad = client.post("/groups/invalid/name", data={**FORM, "name": "Trip"})
    assert bad.status_code == 404
    assert client.post(path, data={"name": "Trip"}).status_code == 400
    api.assert_not_called()
    api.return_value = reply(401, {"error": "invalid_session"})
    assert client.post(path, data={**FORM, "name": "Trip"}).location == "/login"


ALEX, BEA, CAM = (row["id"] for row in DINNER["users"])


def remove_path(user):
    """The confirmation page for one member of Dinner."""
    return f"/groups/{GROUP['id']}/members/{user}/remove"


@pytest.fixture(name="context")
def context_fixture():
    """The group that the shared membership check returns."""
    names = {row["id"]: row["username"] for row in DINNER["users"]}
    with patch("web.group_pages.require_group") as require:
        require.return_value = {**GROUP, "names": names}
        yield require


@pytest.mark.parametrize("user,links", [(ALEX, [BEA, CAM]), (BEA, [BEA])])
def test_departure_links(client, api, user, links):
    """The owner can remove others. Everyone else can only leave."""
    sign_in(client, user_id=user)
    api.return_value = reply(200, [GROUP])
    page = client.get("/groups").text
    shown = [who for who in (ALEX, BEA, CAM) if remove_path(who) in page]
    assert shown == links and ("Leave group" in page) == (user != ALEX)


@pytest.mark.parametrize(
    "user,title", [(ALEX, "Remove bea from Dinner?"), (BEA, "Leave Dinner?")]
)
def test_departure(client, api, context, user, title):
    """Opening the page changes nothing until the person confirms."""
    sign_in(client, user_id=user)
    page = client.get(remove_path(BEA))
    assert page.status_code == 200 and title in page.text
    assert client.post(remove_path(BEA)).status_code == 400
    api.assert_not_called()
    api.return_value = reply(204, None)
    api.return_value.json.side_effect = requests.JSONDecodeError("", "", 0)
    done = client.post(remove_path(BEA), data=FORM)
    assert (done.status_code, done.location) == (303, "/groups")
    assert api.call_args.args[0] == "DELETE"
    path = f"/api/groups/{GROUP['id']}/members/{BEA}"
    assert api.call_args.args[1].endswith(path)
    context.assert_called_with(GROUP["id"])


def test_departure_refusals(client, api, context):
    """Point to Balances only when settling up would help."""
    sign_in(client, user_id=BEA)
    balances = f"/groups/{GROUP['id']}/balances"
    for code, status, message, linked in (
        ("unsettled_balance", 409, "You need a $0 balance", True),
        ("pending_repayment", 409, "waiting for the recipient to confirm", True),
        ("owner_cannot_leave", 409, "owner can’t leave", False),
        ("group_conflict", 409, "Try again", False),
        ("service_unavailable", 503, "Couldn’t confirm", False),
    ):
        api.return_value = reply(status, {"error": code})
        response = client.post(remove_path(BEA), data=FORM)
        assert response.status_code == status and message in response.text
        assert (balances in response.text) == linked
    api.reset_mock()
    assert client.post(remove_path(CAM), data=FORM).status_code == 403
    api.assert_not_called()
    api.return_value = reply(401, {"error": "invalid_session"})
    assert client.post(remove_path(BEA), data=FORM).location == "/login"
    context.return_value["member_ids"] = [ALEX, BEA]
    api.return_value = reply(200, [GROUP])
    assert client.get(remove_path(CAM)).status_code == 404


DELETE_PATH = f"/groups/{GROUP['id']}/delete"


@pytest.mark.parametrize("user,shown", [(ALEX, True), (BEA, False)])
def test_delete_link(client, api, user, shown):
    """Only the owner is offered deletion."""
    sign_in(client, user_id=user)
    api.return_value = reply(200, [GROUP])
    assert (DELETE_PATH in client.get("/groups").text) == shown


def test_delete(client, api, context):
    """Warn first, then delete only after a confirmed form."""
    sign_in(client, user_id=ALEX)
    page = client.get(DELETE_PATH)
    assert page.status_code == 200 and "Delete Dinner?" in page.text
    assert "can’t be undone" in page.text
    assert client.post(DELETE_PATH).status_code == 400
    api.assert_not_called()
    api.return_value = reply(204, None)
    done = client.post(DELETE_PATH, data=FORM)
    assert (done.status_code, done.location) == (303, "/groups")
    assert api.call_args.args[0] == "DELETE"
    assert api.call_args.args[1].endswith(f"/api/groups/{GROUP['id']}")
    context.assert_called_with(GROUP["id"])


def test_delete_refusals(client, api, context):
    """Send the owner to Balances when someone still owes money."""
    sign_in(client, user_id=ALEX)
    for code, status, message in (
        ("unsettled_balance", 409, "Everyone needs a $0 balance"),
        ("pending_repayment", 409, "waiting for the recipient"),
        ("service_unavailable", 503, "Couldn’t confirm"),
    ):
        api.return_value = reply(status, {"error": code})
        response = client.post(DELETE_PATH, data=FORM)
        assert response.status_code == status and message in response.text
        linked = f"/groups/{GROUP['id']}/balances" in response.text
        assert linked == (status == 409)
    api.reset_mock()
    sign_in(client, user_id=BEA)
    assert client.get(DELETE_PATH).status_code == 403
    assert client.post(DELETE_PATH, data=FORM).status_code == 403
    api.assert_not_called()
    assert context.called


def test_outage_is_not_an_empty_list(client, api):
    """Never tell a member they have no groups when the API failed."""
    sign_in(client)
    malformed = [reply(200, body) for body in (None, {}, [None], [{"id": "x"}])]
    for failure in (requests.ConnectionError, [reply(500, {})], *zip(malformed)):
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
    joined = client.post("/invite/resume", data=JOIN)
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
    assert client.post("/invite/resume", data=JOIN).status_code == 503
    assert pending(client) == CODE
    api.side_effect = [reply(404, {"error": "invite_not_found"})]
    response = client.post("/invite/resume", data=JOIN)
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


def open_invite(client, code):
    """Open an invite link and return the fields its confirmation page submits."""
    page = client.get(f"/invite/{code}", follow_redirects=True).text
    assert code in page
    return dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', page))


def test_confirm_joins_displayed_invite(client, api):
    """Confirming the only open invite joins that group."""
    sign_in(client)
    api.return_value = reply(200, GROUP)
    joined = client.post("/invite/resume", data=open_invite(client, CODE))
    assert (joined.status_code, joined.location) == (303, "/groups")
    assert api.call_args.kwargs["json"] == {"invite_code": CODE}


def test_stale_confirmation_joins_nothing(client, api):
    """A tab that shows an older invite joins neither group."""
    sign_in(client)
    other = "JKLMNPQR45"
    first = open_invite(client, CODE)
    open_invite(client, other)
    for form in (first, FORM):
        stale = client.post("/invite/resume", data=form)
        assert stale.status_code == 409 and "another invite" in stale.text
        assert other in stale.text and CODE not in stale.text
        api.assert_not_called()
        assert pending(client) == other
    # The page now shows the newer invite, so confirming it joins that one.
    api.return_value = reply(200, GROUP)
    fields = re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', stale.text)
    assert client.post("/invite/resume", data=dict(fields)).status_code == 303
    assert api.call_args.kwargs["json"] == {"invite_code": other}


def test_sign_in_required(client, api):
    """Signed-out visitors and revoked sessions go to login."""
    with client.session_transaction() as state:
        state["csrf_token"] = "form"
    for path in ("/groups", "/invite/resume"):
        assert client.get(path).location == "/login"
        assert client.post(path, data=FORM).location == "/login"
    api.assert_not_called()
    sign_in(client, pending_invite=CODE)
    api.return_value = reply(401, {"error": "invalid_session"})
    assert client.get("/groups").location == "/login"
    for path in ("/groups", "/invite/resume"):
        assert client.post(path, data=JOIN).location == "/login"
    assert pending(client) == CODE


@pytest.mark.parametrize("is_owner", [True, False])
def test_members_dialog_links(client, api, is_owner):
    """Use real invite and removal URLs with the current member's permissions."""
    other = next(user for user in GROUP["members"] if user["id"] != GROUP["owner_id"])
    sign_in(client, user_id=GROUP["owner_id"] if is_owner else other["id"])
    api.return_value = reply(200, [GROUP])
    page = client.get("/groups").text
    members = re.search(r'<dialog id="manage-.*?</dialog>', page, re.S).group()
    assert f'data-copy-invite="http://localhost/invite/{CODE}"' in members
    assert (f'data-confirm-member="{other["username"]}"' in members) is is_owner
    if is_owner:
        assert f'href="/groups/{GROUP["id"]}/members/{other["id"]}/remove"' in members
        assert 'name="csrf_token" value="form"' in members
