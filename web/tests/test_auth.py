"""Authentication contract tests using Flask's client and real password hashes."""

# Test names describe the behavior under test.
# pylint: disable=missing-function-docstring
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest
from werkzeug.security import check_password_hash

from web.app import create_app
from web.auth import AccountUnavailable
from web.tests.accounts import MemoryAccounts

PASSWORD = "correct-horse-battery-staple"
SECRET = "test-only-secret-key-for-authentication"


class FormParser(HTMLParser):
    """Collect input attributes without depending on template formatting."""

    def __init__(self):
        super().__init__()
        self.inputs = []

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            self.inputs.append(dict(attrs))


@pytest.fixture(name="accounts")
def fixture_accounts():
    """Provide an isolated account store with real Werkzeug hashing."""
    return MemoryAccounts()


@pytest.fixture(name="app")
def fixture_app(accounts):
    """Create an application with explicitly configured test credentials."""
    application = create_app(accounts, secret_key=SECRET)
    application.config.update(TESTING=True)
    return application


@pytest.fixture(name="client")
def fixture_client(app):
    """Provide a fresh browser session."""
    return app.test_client()


@pytest.fixture(name="member")
def fixture_member(accounts):
    """Register a member and retain the actual assigned identifier."""
    user_id = accounts.register("member", PASSWORD)
    assert isinstance(user_id, str) and user_id
    return {"username": "member", "password": PASSWORD, "user_id": user_id}


@pytest.fixture(name="outsider")
def fixture_outsider(accounts):
    """Register an independent account with different credentials."""
    password = "another-secure-password"
    user_id = accounts.register("outsider", password)
    assert isinstance(user_id, str) and user_id
    return {"username": "outsider", "password": password, "user_id": user_id}


def form_inputs(response):
    """Parse the rendered HTML inputs."""
    parser = FormParser()
    parser.feed(response.get_data(as_text=True))
    parser.close()
    return parser.inputs


def csrf_token(client, path="/login"):
    """Obtain the token from the rendered form and verify session binding."""
    response = client.get(path)
    assert response.status_code == 200
    tokens = [
        field.get("value")
        for field in form_inputs(response)
        if field.get("name") == "csrf_token" and field.get("type") == "hidden"
    ]
    assert tokens and all(tokens)
    with client.session_transaction() as session:
        assert session["csrf_token"] == tokens[0]
    return tokens[0]


def credentials(path, username="member", password=PASSWORD):
    """Build the public form payload for either authentication endpoint."""
    data = {"username": username, "password": password}
    if path == "/signup":
        data["password_confirmation"] = password
    return data


def submit(client, path, username="member", password=PASSWORD, **updates):
    """Submit a valid CSRF token with optional form overrides."""
    data = credentials(path, username, password)
    data["csrf_token"] = csrf_token(client, path)
    data.update(updates)
    return client.post(path, data=data)


def assert_redirect(response, destination):
    """Require an exact local redirect without an external authority."""
    assert response.status_code == 302
    location = response.headers["Location"]
    parsed = urlsplit(location)
    assert not parsed.scheme
    assert not parsed.netloc
    assert location == destination


def assert_anonymous(client):
    """Verify both session state and protection of the account page."""
    with client.session_transaction() as session:
        assert "user_id" not in session
    assert_redirect(client.get("/account"), "/login")


def test_explicit_secret_overrides_environment(monkeypatch, accounts):
    monkeypatch.setenv("SECRET_KEY", "environment-secret")
    application = create_app(accounts, secret_key=SECRET)
    assert application.secret_key == SECRET


def test_secret_from_environment(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", SECRET)
    application = create_app()
    assert application.secret_key == SECRET
    assert application.test_client().get("/login").status_code == 200


@pytest.mark.parametrize("value", [None, ""])
def test_missing_secret_rejected(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("SECRET_KEY", raising=False)
    else:
        monkeypatch.setenv("SECRET_KEY", value)
    with pytest.raises((RuntimeError, ValueError)):
        create_app()


@pytest.mark.parametrize("path", ["/login", "/signup"])
def test_authentication_forms(client, path):
    response = client.get(path)
    assert response.status_code == 200
    fields = {field.get("name"): field for field in form_inputs(response)}
    assert "username" in fields
    assert fields["password"].get("type") == "password"
    if path == "/signup":
        assert fields["password_confirmation"].get("type") == "password"
    assert csrf_token(client, path)
    assert_anonymous(client)


def test_account_requires_authentication(client):
    assert_anonymous(client)


def test_logout_requires_post(client):
    assert client.get("/logout").status_code == 405


def test_memory_accounts_hash_and_authenticate(accounts, member, outsider):
    assert member["user_id"] != outsider["user_id"]
    for user in (member, outsider):
        username = user["username"]
        password = user["password"]
        stored = accounts.hashes[username]
        assert stored.startswith("scrypt:32768:8:3$")
        assert password not in stored
        assert check_password_hash(stored, password)
        assert not check_password_hash(stored, "incorrect-password")
        assert accounts.authenticate(username, password) == user["user_id"]
    assert accounts.authenticate("member", outsider["password"]) is None
    assert accounts.authenticate("outsider", member["password"]) is None
    assert accounts.authenticate("unknown", PASSWORD) is None


def test_password_hashes_use_independent_salts(accounts):
    first = accounts.register("first", PASSWORD)
    second = accounts.register("second", PASSWORD)
    assert first and second and first != second
    assert accounts.hashes["first"] != accounts.hashes["second"]
    for username in ("first", "second"):
        assert check_password_hash(accounts.hashes[username], PASSWORD)


def test_duplicate_registration_preserves_credentials(accounts, member):
    original = accounts.hashes["member"]
    assert accounts.register("member", "replacement-password") is None
    assert accounts.hashes["member"] == original
    assert accounts.authenticate("member", PASSWORD) == member["user_id"]
    assert accounts.authenticate("member", "replacement-password") is None


@pytest.mark.parametrize("username", ["abc", "a" * 32, "A_9", "123", "___"])
def test_signup_accepts_username_boundaries(client, accounts, username):
    response = submit(client, "/signup", username=username)
    assert_redirect(response, "/account")
    normalized = username.lower()
    assert normalized in accounts.hashes
    user_id = accounts.authenticate(normalized, PASSWORD)
    assert isinstance(user_id, str) and user_id
    with client.session_transaction() as session:
        assert session["user_id"] == user_id
    assert client.get("/account").status_code == 200


@pytest.mark.parametrize(
    "username",
    [
        "",
        " ",
        "ab",
        "  ab  ",
        "a" * 33,
        "abc def",
        "abc-def",
        "abc.def",
        "abc/def",
        "abc@def",
        "abc\ndef",
        "abc\x00def",
        "café",
        "用户名称",
        "abc１２３",
        "abcK",
    ],
)
def test_signup_rejects_invalid_usernames(client, accounts, username):
    response = submit(client, "/signup", username=username)
    assert response.status_code == 400
    assert not accounts.hashes
    assert_anonymous(client)


def test_username_normalization_across_signup_and_login(client, accounts):
    response = submit(client, "/signup", username="  MiXeD_123  ")
    assert_redirect(response, "/account")
    assert set(accounts.hashes) == {"mixed_123"}
    with client.session_transaction() as session:
        user_id = session["user_id"]
    token = csrf_token(client, "/account")
    assert_redirect(client.post("/logout", data={"csrf_token": token}), "/login")
    response = submit(client, "/login", username="  MIXED_123  ")
    assert_redirect(response, "/account")
    with client.session_transaction() as session:
        assert session["user_id"] == user_id


@pytest.mark.parametrize("length", [12, 128])
def test_password_boundaries_accepted(client, accounts, length):
    password = "p" * length
    response = submit(client, "/signup", password=password)
    assert_redirect(response, "/account")
    assert check_password_hash(accounts.hashes["member"], password)
    assert accounts.authenticate("member", password)


@pytest.mark.parametrize("length", [0, 1, 11, 129])
def test_password_boundaries_rejected(client, accounts, length):
    response = submit(client, "/signup", password="p" * length)
    assert response.status_code == 400
    assert not accounts.hashes
    assert_anonymous(client)


def test_password_whitespace_preserved(client, accounts):
    password = "  secret phrase  "
    assert_redirect(submit(client, "/signup", password=password), "/account")
    assert accounts.authenticate("member", password)
    assert accounts.authenticate("member", password.strip()) is None


def test_confirmation_mismatch(client, accounts):
    response = submit(client, "/signup", password_confirmation="different-password")
    assert response.status_code == 400
    assert not accounts.hashes
    assert PASSWORD not in response.get_data(as_text=True)
    assert_anonymous(client)


@pytest.mark.parametrize("field", ["username", "password", "password_confirmation"])
def test_signup_missing_fields(client, accounts, field):
    data = credentials("/signup")
    del data[field]
    data["csrf_token"] = csrf_token(client, "/signup")
    assert client.post("/signup", data=data).status_code == 400
    assert not accounts.hashes
    assert_anonymous(client)


def test_duplicate_signup_normalized(client, accounts, member):
    original = accounts.hashes[member["username"]]
    response = submit(client, "/signup", "  MEMBER  ", "replacement-password")
    assert response.status_code == 409
    assert accounts.hashes == {"member": original}
    assert accounts.authenticate("member", PASSWORD) == member["user_id"]
    assert_anonymous(client)


@pytest.mark.parametrize(
    ("username", "password"),
    [("member", "incorrect-password"), ("unknown", PASSWORD), ("member", "short")],
)
def test_invalid_login(client, member, username, password):
    assert member["user_id"]
    response = submit(client, "/login", username, password)
    assert response.status_code == 401
    assert password not in response.get_data(as_text=True)
    assert_anonymous(client)


def test_login_uses_correct_account(client, member, outsider):
    response = submit(client, "/login", outsider["username"], outsider["password"])
    assert_redirect(response, "/account")
    with client.session_transaction() as session:
        assert session["user_id"] == outsider["user_id"]
        assert session["user_id"] != member["user_id"]
    assert client.get("/account").status_code == 200


@pytest.mark.parametrize("path", ["/login", "/signup", "/logout"])
@pytest.mark.parametrize("invalid", [None, "", "invalid-csrf-token"])
def test_csrf_required(client, accounts, member, path, invalid):
    if path == "/logout":
        assert_redirect(submit(client, "/login"), "/account")
        csrf_token(client, "/account")
        data = {}
    else:
        csrf_token(client, path)
        data = credentials(path, "new_user" if path == "/signup" else "member")
    if invalid is not None:
        data["csrf_token"] = invalid
    response = client.post(path, data=data)
    assert response.status_code == 400
    assert set(accounts.hashes) == {"member"}
    with client.session_transaction() as session:
        if path == "/logout":
            assert session["user_id"] == member["user_id"]
        else:
            assert "user_id" not in session


@pytest.mark.parametrize("path", ["/login", "/signup", "/logout"])
def test_csrf_rejects_uninitialized_session(client, path):
    data = credentials(path) if path != "/logout" else {}
    data["csrf_token"] = "unsolicited-token"
    assert client.post(path, data=data).status_code == 400
    assert_anonymous(client)


def test_csrf_tokens_bound_to_browser_session(app, client, accounts):
    another_client = app.test_client()
    foreign_token = csrf_token(another_client, "/signup")
    local_token = csrf_token(client, "/signup")
    assert foreign_token != local_token
    data = credentials("/signup")
    data["csrf_token"] = foreign_token
    assert client.post("/signup", data=data).status_code == 400
    assert not accounts.hashes
    assert_anonymous(client)


@pytest.mark.parametrize("path", ["/login", "/signup"])
def test_success_rotates_session(client, accounts, path):
    if path == "/login":
        accounts.register("member", PASSWORD)
    old_token = csrf_token(client, path)
    with client.session_transaction() as session:
        session["stale"] = "discard-me"
        session["user_id"] = "previous-user"
        session["next"] = "https://example.invalid/"
    data = credentials(path)
    data["csrf_token"] = old_token
    response = client.post(path, data=data)
    assert_redirect(response, "/account")
    expected = accounts.authenticate("member", PASSWORD)
    assert expected
    with client.session_transaction() as session:
        assert session["user_id"] == expected
        assert "stale" not in session
        assert "next" not in session
        assert session.get("csrf_token") != old_token
        assert PASSWORD not in repr(dict(session))
    new_token = csrf_token(client, "/account")
    assert new_token != old_token
    assert client.post("/logout", data={"csrf_token": old_token}).status_code == 400
    assert client.get("/account").status_code == 200


def test_logout_clears_session(client, member):
    assert_redirect(submit(client, "/login", member["username"]), "/account")
    token = csrf_token(client, "/account")
    with client.session_transaction() as session:
        session["stale"] = "discard-me"
        session["pending_invite"] = "invite_123"
    response = client.post("/logout", data={"csrf_token": token})
    assert_redirect(response, "/login")
    with client.session_transaction() as session:
        assert "user_id" not in session
        assert "stale" not in session
        assert "pending_invite" not in session
        assert session.get("csrf_token") != token
    assert_anonymous(client)
    assert csrf_token(client) != token


@pytest.mark.parametrize("path", ["/login", "/signup"])
@pytest.mark.parametrize("invite", ["a", "Yash_42-test", "A" * 128])
def test_safe_pending_invite_preserved(client, accounts, path, invite):
    if path == "/login":
        accounts.register("member", PASSWORD)
    with client.session_transaction() as session:
        session["pending_invite"] = invite
        session["stale"] = "discard-me"
    response = submit(client, path)
    assert_redirect(response, "/invite/resume")
    with client.session_transaction() as session:
        assert session["pending_invite"] == invite
        assert session["user_id"] == accounts.authenticate("member", PASSWORD)
        assert "stale" not in session
    assert client.get("/account").status_code == 200


@pytest.mark.parametrize(
    "invite",
    [
        None,
        "",
        "a" * 129,
        "https://example.invalid/",
        "//example.invalid",
        "/account",
        "../invite",
        "abc.def",
        "abc def",
        "abc\n",
        "abc%2Fdef",
        "café",
        42,
        ["opaque"],
        {"token": "opaque"},
    ],
)
def test_unsafe_pending_invite_discarded(client, accounts, invite):
    with client.session_transaction() as session:
        session["pending_invite"] = invite
    response = submit(client, "/signup")
    assert_redirect(response, "/account")
    with client.session_transaction() as session:
        assert "pending_invite" not in session
        assert session["user_id"] == accounts.authenticate("member", PASSWORD)


@pytest.mark.parametrize("path", ["/login", "/signup"])
@pytest.mark.parametrize(
    "target",
    ["https://example.invalid/", "//example.invalid", "/admin", "/invite/resume"],
)
def test_untrusted_redirect_parameters_ignored(client, accounts, path, target):
    if path == "/login":
        accounts.register("member", PASSWORD)
    data = credentials(path)
    data.update(
        csrf_token=csrf_token(client, path),
        next=target,
        redirect=target,
        pending_invite="untrusted_form_invite",
    )
    response = client.post(
        path,
        query_string={"next": target, "redirect": target},
        data=data,
    )
    assert_redirect(response, "/account")
    with client.session_transaction() as session:
        assert "pending_invite" not in session


@pytest.mark.parametrize("path", ["/login", "/signup"])
def test_unavailable_account_integration(path):
    application = create_app(accounts=None, secret_key=SECRET)
    application.config.update(TESTING=True)
    browser = application.test_client()
    assert browser.get(path).status_code == 200
    response = submit(browser, path)
    assert response.status_code == 503
    assert PASSWORD not in response.get_data(as_text=True)
    assert_anonymous(browser)


@pytest.mark.parametrize("path", ["/login", "/signup"])
def test_unavailable_integration_still_requires_csrf(path):
    application = create_app(secret_key=SECRET)
    application.config.update(TESTING=True)
    browser = application.test_client()
    assert browser.post(path, data=credentials(path)).status_code == 400
    assert_anonymous(browser)


def test_account_page_does_not_expose_credentials(client, accounts, member):
    assert_redirect(submit(client, "/login", member["username"]), "/account")
    response = client.get("/account")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert PASSWORD not in html
    assert accounts.hashes["member"] not in html
    assert not re.search(r"scrypt:32768:8:3\$", html)


def test_health_and_landing(client):
    assert client.get("/health").get_json() == {"status": "ok"}
    assert_redirect(client.get("/"), "/login")
    assert_redirect(submit(client, "/signup"), "/account")
    assert_redirect(client.get("/"), "/account")


def test_invite_survives_failed_login_then_signup(client):
    with client.session_transaction() as state:
        state["pending_invite"] = "opaque_abc"
    assert submit(client, "/login").status_code == 401
    assert submit(client, "/signup", password_confirmation="wrong").status_code == 400
    assert_redirect(submit(client, "/signup"), "/invite/resume")
    with client.session_transaction() as state:
        assert state["pending_invite"] == "opaque_abc"
        assert state["user_id"]


def test_readiness_and_cookie_policy(client):
    assert (
        create_app(None, secret_key=SECRET).test_client().get("/ready").status_code
        == 503
    )
    assert client.get("/ready").status_code == 200
    response = client.get("/login")
    assert response.cache_control.no_store
    cookie = response.headers["Set-Cookie"]
    for attribute in ("HttpOnly", "Secure", "SameSite=Lax"):
        assert attribute in cookie
    assert client.post("/login", data={"csrf_token": "é"}).status_code == 400
    with pytest.raises(RuntimeError):
        create_app(secret_key="   ")


@pytest.mark.parametrize("path", ["/logout", "/login"])
def test_previous_identity_revoked(client, member, path):
    assert_redirect(submit(client, "/login", member["username"]), "/account")
    previous = client.get_cookie("session").value
    response = client.post(
        path,
        data={
            "csrf_token": csrf_token(client, "/account"),
            "username": member["username"],
            "password": "unrelated password",
        },
    )
    assert response.status_code == (302 if path == "/logout" else 401)
    assert_anonymous(client)
    client.set_cookie("session", previous)
    assert_redirect(client.get("/account"), "/login")
    assert_anonymous(client)


def test_invalid_login_invite_ignored(client, member):
    with client.session_transaction() as state:
        state["pending_invite"] = "//example.invalid"
    assert_redirect(submit(client, "/login", member["username"]), "/account")
    with client.session_transaction() as state:
        assert "pending_invite" not in state


def unavailable(*_args):
    """Simulate an adapter translating a failed transport."""
    raise AccountUnavailable("private upstream details")


@pytest.mark.parametrize("result", [False, None, "true", 1])
def test_readiness_requires_explicit_success(client, accounts, monkeypatch, result):
    monkeypatch.setattr(accounts, "ready", lambda: result)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.get_json() == {"ready": False}
    assert response.cache_control.no_store
    assert client.get("/health").status_code == 200


def test_readiness_recovers(client, accounts, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(accounts, "ready", unavailable)
        assert client.get("/ready").status_code == 503
    assert client.get("/ready").get_json() == {"ready": True}


@pytest.mark.parametrize("operation", ["authenticate", "issue_session"])
def test_login_outage_keeps_invitation(
    client, accounts, member, monkeypatch, operation
):
    with client.session_transaction() as state:
        state["pending_invite"] = "opaque_abc"
    monkeypatch.setattr(accounts, operation, unavailable)
    response = submit(client, "/login", member["username"])
    assert response.status_code == 503
    assert b"private upstream details" not in response.data
    assert_anonymous(client)
    with client.session_transaction() as state:
        assert state["pending_invite"] == "opaque_abc"


def test_invalid_session_response(client, accounts, monkeypatch):
    monkeypatch.setattr(accounts, "issue_session", lambda _user: " ")
    assert submit(client, "/signup").status_code == 503
    assert_anonymous(client)


def test_protected_route_fails_closed(client, accounts, member, monkeypatch):
    assert_redirect(submit(client, "/login", member["username"]), "/account")
    monkeypatch.setattr(accounts, "valid_session", unavailable)
    assert client.get("/account").status_code == 503
    monkeypatch.setattr(accounts, "valid_session", lambda *_args: "false")
    assert_redirect(client.get("/account"), "/login")


@pytest.mark.parametrize("path", ["/login", "/signup"])
def test_head_auth_does_not_revoke_session(client, member, path):
    assert_redirect(submit(client, "/login", member["username"]), "/account")
    response = client.head(path)
    assert response.status_code == 200
    assert client.get("/account").status_code == 200
