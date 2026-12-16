"""Protected balances with a signed Flask session and in-process HTTP responses."""

from functools import wraps
from hmac import compare_digest
import re
from unittest.mock import Mock, call
from uuid import UUID, uuid4

from flask import Flask, abort, redirect, request, session, template_rendered, url_for
import pytest
from requests import Timeout

from web.app import create_app
from web.balance_pages import create_balance_pages
from web.tests.balance_preview import (
    BASE,
    BRIAN,
    DINNER,
    GROUP,
    MIHIR,
    PAYMENT,
    THEO,
    DinnerAPI,
)

URL = f"/groups/{DINNER}/balances"
ORIGIN = "https://api.invalid"
SESSIONS = {THEO: "dummy-sender", BRIAN: "dummy-recipient"}
REVIEW = {"action": "review", "member": BRIAN, "amount": "10.01"}
RECEIPT = {"action": "receipt", "payment_id": PAYMENT}


def _login_required(view):
    """Stand in for the host's session validation and CSRF check."""

    @wraps(view)
    def protected(*args, **kwargs):
        if request.method == "GET":
            session.setdefault("csrf_token", uuid4().hex)
        else:
            expected = session.get("csrf_token")
            supplied = request.form.get("csrf_token", "")
            if (
                not expected
                or not supplied.isascii()
                or not compare_digest(expected, supplied)
            ):
                abort(400)
        actor = session.get("user_id")
        if actor not in SESSIONS or SESSIONS[actor] != session.get("session_id"):
            return redirect("/login")
        return view(*args, **kwargs)

    return protected


def _require_group(group_id):
    if group_id != DINNER:
        abort(404)
    return {
        **GROUP,
        "owner_id": BRIAN,
        "invite_code": "dummy-invitation",
        "user_id": session["user_id"],
        "session_id": session["session_id"],
    }


@pytest.fixture(name="http")
def http_fixture(monkeypatch):
    """Translate just the preview's API responses at the Requests boundary."""
    dinners = {uid: DinnerAPI(uid) for uid in SESSIONS}

    def respond(method, url, **options):
        assert url.startswith(ORIGIN + "/api/")
        assert options["timeout"] == 3 and options["allow_redirects"] is False
        headers = options["headers"]
        actor = next(
            uid
            for uid, token in SESSIONS.items()
            if headers["Authorization"] == f"Bearer {token}"
        )
        status, body = dinners[actor](
            method, url.removeprefix(ORIGIN), headers=headers, json=options["json"]
        )
        response = Mock(status_code=status)
        response.json.return_value = body
        return response

    http = Mock(side_effect=respond)
    monkeypatch.setattr("web.balance_client.requests.request", http)
    return http


def _host(actor=THEO):
    app = Flask("web")
    app.config.update(TESTING=True, SECRET_KEY=uuid4().bytes, API_URL=ORIGIN + "/")
    loader = Mock(side_effect=_require_group)
    app.register_blueprint(create_balance_pages(loader, _login_required))
    client = app.test_client()
    if actor:
        with client.session_transaction() as state:
            state.update(user_id=actor, session_id=SESSIONS[actor])
    return client, loader


def _csrf(page, count=1):
    forms = re.findall(
        r'<form\b[^>]*\bmethod="post"[^>]*>(.*?)</form>', page.text, re.S
    )
    assert len(forms) == count
    tokens = [re.findall(r'name="csrf_token" value="([^"]+)"', form) for form in forms]
    assert len(tokens[0]) == 1 and all(item == tokens[0] for item in tokens)
    assert page.headers["Cache-Control"] == "no-store"
    return tokens[0][0]


def _key(review):
    key = re.search(r'name="key" value="([^"]+)"', review.text)[1]
    assert UUID(key).version == 4
    return key


def test_only_registered_with_both_adapters():
    """The real host requires login and both adapters are mandatory."""
    assert (
        create_app(secret_key="route-test").test_client().get(URL).location == "/login"
    )
    with pytest.raises(TypeError):
        create_balance_pages(None, _login_required)
    with pytest.raises(TypeError):
        create_balance_pages(_require_group, None)


def test_protected_read(http):
    """Only display fields reach the template's group. Only the host supplies identity."""
    client, loader = _host()
    with client.application.test_request_context():
        assert url_for("balance_pages.balances", group_id=DINNER) == URL
    captured = []

    def capture(sender, template, context):
        assert sender is client.application and template.name == "balances.html"
        captured.append(context["group"])

    with template_rendered.connected_to(capture, client.application):
        page = client.get(f"{URL}?user_id={BRIAN}")
    assert page.status_code == 200 and '<b class="debt">−$' in page.text
    assert set(captured[0]) == {"id", "name", "user_id", "member_ids", "names"}
    assert SESSIONS[THEO] not in page.text and "dummy-invitation" not in page.text
    loader.assert_called_once_with(DINNER)
    assert http.call_args_list == [
        call(
            "GET",
            ORIGIN + BASE + resource,
            headers={"Authorization": f"Bearer {SESSIONS[THEO]}"},
            json=None,
            timeout=3,
            allow_redirects=False,
        )
        for resource in ("/balances", "/repayments")
    ]


@pytest.mark.parametrize("actor", [None, THEO])
def test_login_precedes_group_access(http, actor):
    """Anonymous and revoked sessions cannot reach the group loader."""
    client, loader = _host(actor)
    if actor:
        with client.session_transaction() as state:
            state["session_id"] = "dummy-revoked"
    page = client.get(URL)
    assert page.status_code == 302 and page.location == "/login"
    assert page.headers["Cache-Control"] == "no-store"
    loader.assert_not_called()
    http.assert_not_called()


@pytest.mark.parametrize("action", ["review", "receipt", "back", "save"])
@pytest.mark.parametrize("fields", [{}, {"csrf_token": "wrong"}])
def test_all_actions_require_csrf(http, action, fields):
    """Even a review or back action must pass CSRF before loading group data."""
    client, loader = _host()
    with client.session_transaction() as state:
        state["csrf_token"] = uuid4().hex
    page = client.post(URL, data={"action": action, **fields})
    assert page.status_code == 400 and page.headers["Cache-Control"] == "no-store"
    loader.assert_not_called()
    http.assert_not_called()


@pytest.mark.parametrize(
    "changes, status",
    [
        ({"id": BRIAN}, 403),
        ({"user_id": BRIAN}, 403),
        ({"session_id": "dummy-stale"}, 403),
        ({"member_ids": [MIHIR, BRIAN]}, 403),
        ({"names": {}}, 503),
    ],
)
def test_inconsistent_group_stops_before_http(http, changes, status):
    """A previous group or identity must not be used for a new request."""
    client, loader = _host()
    loader.side_effect = lambda gid: {**_require_group(gid), **changes}
    page = client.get(URL)
    assert page.status_code == status and "Dinner" not in page.text
    assert page.headers["Cache-Control"] == "no-store"
    http.assert_not_called()


def test_reject_invalid_group_path(http):
    """Malformed IDs do not reach either adapter."""
    client, loader = _host()
    assert client.get("/groups/not-an-id/balances").status_code == 404
    loader.assert_not_called()
    http.assert_not_called()


def test_membership_changed_after_review(http):
    """A signed review cannot authorize a former member's submission."""
    client, loader = _host()
    token = _csrf(client.get(URL))
    key = _key(client.post(URL, data={**REVIEW, "csrf_token": token}))
    loader.side_effect = lambda gid: {
        **_require_group(gid),
        "member_ids": [MIHIR, BRIAN],
    }
    http.reset_mock()
    page = client.post(URL, data={"action": "save", "csrf_token": token, "key": key})
    assert page.status_code == 403
    http.assert_not_called()


def test_review_back_then_send(http):
    """Review and back are read-only. The create uses the reviewed payload and UUID."""
    client, loader = _host()
    token = _csrf(client.get(URL))
    form = {**REVIEW, "csrf_token": token}
    first = client.post(URL, data=form)
    assert _csrf(first) == token
    back = client.post(
        URL, data={"action": "back", "key": _key(first), "csrf_token": token}
    )
    assert 'value="10.01"' in back.text and _csrf(back) == token
    review = client.post(URL, data=form)
    key = _key(review)
    assert key != _key(first)
    assert all(c.args[0] == "GET" for c in http.call_args_list)
    saved = client.post(
        URL,
        data={"action": "save", "csrf_token": token, "key": key, "amount": "20.00"},
    )
    assert saved.status_code == 303 and saved.location == URL
    assert saved.headers["Cache-Control"] == "no-store"
    http.assert_called_with(
        "POST",
        ORIGIN + BASE + "/repayments",
        headers={"Authorization": f"Bearer {SESSIONS[THEO]}", "Idempotency-Key": key},
        json={"payer_id": THEO, "recipient_id": BRIAN, "amount_cents": 1001},
        timeout=3,
        allow_redirects=False,
    )
    assert loader.call_args_list == [call(DINNER)] * 5
    after = client.get(saved.location)
    assert '<b class="debt">−$30.00</b>' in after.text and "$9.99" in after.text


def test_receipt_by_id(http):
    """An ambiguous direct receipt leads to explicit review and a bodyless confirm."""
    client, _ = _host(BRIAN)
    token = _csrf(client.get(URL), count=2)
    conflict = client.post(
        URL, data={**REVIEW, "member": THEO, "amount": "10", "csrf_token": token}
    )
    assert conflict.status_code == 409 and _csrf(conflict, count=2) == token
    review = client.post(URL, data={**RECEIPT, "csrf_token": token})
    assert _csrf(review) == token and "Confirm receipt" in review.text
    assert all(c.args[0] == "GET" for c in http.call_args_list)
    saved = client.post(
        URL, data={"action": "save", "csrf_token": token, "key": _key(review)}
    )
    http.assert_called_with(
        "POST",
        f"{ORIGIN}/api/repayments/{PAYMENT}/confirm",
        headers={"Authorization": f"Bearer {SESSIONS[BRIAN]}"},
        json=None,
        timeout=3,
        allow_redirects=False,
    )
    assert saved.status_code == 303
    after = client.get(URL)
    assert '<b class="credit">+$20.00</b>' in after.text and "Confirmed" in after.text
    assert "Incoming · Pending" not in after.text


@pytest.mark.parametrize(
    "status, code", [(401, "invalid_session"), (403, "forbidden"), (503, "unavailable")]
)
def test_protected_api_refusal(http, status, code):
    """An upstream refusal never exposes sample balances or raw response details."""
    client, _ = _host()
    http.side_effect = None
    http.return_value.status_code = status
    http.return_value.json.return_value = {"error": code, "detail": SESSIONS[THEO]}
    page = client.get(URL)
    assert page.status_code == status and page.headers["Cache-Control"] == "no-store"
    assert SESSIONS[THEO] not in page.text and "Dinner" not in page.text
    assert "<form" not in page.text and http.call_count == 1


def test_lost_response_reconciles_without_resend(http):
    """A timeout after a successful POST requires a history read, never a retry."""
    client, _ = _host()
    token = _csrf(client.get(URL))
    key = _key(client.post(URL, data={**REVIEW, "csrf_token": token}))
    respond = http.side_effect

    def lose_response(method, *args, **kwargs):
        result = respond(method, *args, **kwargs)
        if method == "POST":
            raise Timeout
        return result

    http.side_effect = lose_response
    page = client.post(URL, data={"action": "save", "csrf_token": token, "key": key})
    assert page.status_code == 503 and "Reload history" in page.text
    assert "<form" not in page.text
    assert "$9.99" in client.get(URL).text
    assert sum(c.args[0] == "POST" for c in http.call_args_list) == 1
