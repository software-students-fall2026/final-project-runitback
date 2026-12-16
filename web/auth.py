"""Account service interface and authentication routes."""

from functools import wraps
import re
import secrets
from typing import Protocol, runtime_checkable

from flask import (
    Blueprint,
    Flask,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

_USERNAME = re.compile(r"[a-z0-9_]{3,32}", re.ASCII)
_INVITE = re.compile(r"[A-Za-z0-9_-]{1,128}", re.ASCII)

auth = Blueprint("auth", __name__)


class AccountUnavailable(Exception):
    """Adapters translate transport failures and timeouts to this error."""


@runtime_checkable
class AccountService(Protocol):
    """Storage contract for normalized usernames and credentials."""

    def ready(self) -> bool:
        """Check account and session availability with a bounded timeout."""

    def register(self, username: str, password: str) -> str | None:
        """Return a new user ID, or None for a duplicate username."""
        ...

    def authenticate(self, username: str, password: str) -> str | None:
        """Return the user ID for valid credentials, otherwise None."""
        ...

    def issue_session(self, user_id: str) -> str:
        """Create a revocable session for the authenticated identity."""

    def valid_session(self, user_id: str, token: str) -> bool:
        """Verify session ownership and expiry."""

    def revoke_session(self, token: str) -> None:
        """Invalidate this session across web workers."""


def register_auth(app: Flask, accounts: AccountService | None = None) -> None:
    """Attach account routes to a configured RunItBack host before serving.

    The host owns its index endpoint, templates, secret and cookie policy.
    Registering twice or shadowing an existing route is a startup error.
    """
    if not app.secret_key or not app.secret_key.strip():
        raise RuntimeError("SECRET_KEY is required")
    if accounts is not None and not isinstance(accounts, AccountService):
        raise TypeError("Incomplete account service")
    if "accounts" in app.extensions or auth.name in app.blueprints:
        raise RuntimeError("Account integration is already registered")
    reserved = {"/login", "/logout", "/signup", "/account", "/health", "/ready"}
    for rule in app.url_map.iter_rules():
        if rule.rule in reserved or rule.endpoint in {"health", "ready"}:
            raise RuntimeError(f"Account route conflicts with {rule.rule}")

    app.extensions["accounts"] = accounts
    app.register_blueprint(auth)

    @app.get("/health")
    def health():
        """Report web process liveness."""
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        """Require a positive dependency check on every readiness probe."""
        try:
            available = accounts is not None and accounts.ready() is True
        except AccountUnavailable:
            available = False
        return (
            {"ready": available},
            200 if available else 503,
            {"Cache-Control": "no-store"},
        )


@auth.app_errorhandler(AccountUnavailable)
def account_unavailable(_error):
    """Do not expose upstream details or misreport an outage as bad credentials."""
    if "pending_revocation" in session:
        return (
            "Sign-out could not be confirmed. Retry login after service recovery.",
            503,
        )
    return "Account service unavailable. Please try again later.", 503


def _forget_identity():
    """Revoke a previous browser identity even if account switching fails."""
    token = session.pop("session_id", None) or session.pop("pending_revocation", None)
    session.pop("user_id", None)
    accounts = current_app.extensions["accounts"]
    if token:
        session["pending_revocation"] = token
        if accounts is None:
            raise AccountUnavailable
        accounts.revoke_session(token)
        session.pop("pending_revocation")


def _new_token() -> str:
    """Issue a fresh session-bound CSRF token."""
    token = secrets.token_urlsafe(32)
    session["csrf_token"] = token
    return token


@auth.before_request
def protect_forms() -> None:
    """Initialize form tokens on GET and validate state-changing requests."""
    if request.method == "GET":
        if not session.get("csrf_token"):
            _new_token()
        return
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected = session.get("csrf_token")
        supplied = request.form.get("csrf_token", "")
        if (
            not isinstance(expected, str)
            or not expected
            or not supplied.isascii()
            or not secrets.compare_digest(expected, supplied)
        ):
            abort(400, description="This form expired. Reload the page and try again.")


@auth.after_request
def prevent_caching(response):
    """Keep account pages and form tokens out of browser caches."""
    response.headers["Cache-Control"] = "no-store"
    return response


def _form(signing_up: bool, error: str | None = None, status: int = 200):
    """Render the appropriate form without echoing passwords."""
    return (
        render_template(
            "auth.html",
            signing_up=signing_up,
            error=error,
            username=request.form.get("username", "").strip()[:32],
        ),
        status,
    )


def _start_session(user_id: str):
    """Replace prior session state and retain only a safe invitation token."""
    if not isinstance(user_id, str) or not user_id.strip():
        raise AccountUnavailable
    invite = session.get("pending_invite")
    token = current_app.extensions["accounts"].issue_session(user_id)
    if not isinstance(token, str) or not token.strip():
        raise AccountUnavailable
    session.clear()
    session["session_id"] = token
    session["user_id"] = user_id
    _new_token()
    if isinstance(invite, str) and _INVITE.fullmatch(invite):
        session["pending_invite"] = invite
        return redirect("/invite/resume")
    return redirect(url_for("auth.account"))


def _credentials(signing_up: bool):
    """Validate credentials and delegate account operations to storage."""
    if request.method != "POST":
        return _form(signing_up)

    _forget_identity()
    accounts: AccountService | None = current_app.extensions["accounts"]
    if accounts is None:
        return _form(
            signing_up, "Accounts are temporarily unavailable. Try again later.", 503
        )

    raw_username = request.form.get("username", "").strip()
    username = raw_username.lower()
    password = request.form.get("password", "")
    valid_name = raw_username.isascii() and _USERNAME.fullmatch(username)
    valid_password = 12 <= len(password) <= 128
    if not signing_up:
        identity = (
            accounts.authenticate(username, password)
            if valid_name and valid_password
            else None
        )
        if identity is None:
            return _form(False, "Incorrect username or password.", 401)
        return _start_session(identity)
    return _register(accounts, username, password, valid_name)


def _register(accounts, username, password, valid_name):
    """Apply signup policy before contacting the account service."""
    if not valid_name:
        return _form(True, "Use 3–32 letters, numbers or underscores.", 400)
    if not 12 <= len(password) <= 128:
        return _form(True, "Use a password with 12–128 characters.", 400)
    if password != request.form.get("password_confirmation"):
        return _form(True, "Your passwords do not match. Try again.", 400)
    user_id = accounts.register(username, password)
    if user_id is None:
        return _form(True, "That username is taken. Choose another one.", 409)
    try:
        return _start_session(user_id)
    except AccountUnavailable:
        return _form(
            False, "Account created. Log in when the service is available.", 503
        )


@auth.route("/signup", methods=["GET", "POST"])
def signup():
    """Register a new account."""
    return _credentials(True)


@auth.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing account."""
    return _credentials(False)


@auth.post("/logout")
def logout():
    """End the current session."""
    session.pop("pending_invite", None)
    _forget_identity()
    session.clear()
    return redirect(url_for("auth.login"))


def login_required(view):
    """Require a signed-in identity without deciding group permissions."""

    @wraps(view)
    def protected(*args, **kwargs):
        if request.blueprint != auth.name:
            protect_forms()
        accounts = current_app.extensions["accounts"]
        user_id = session.get("user_id")
        token = session.get("session_id")
        if (
            not user_id
            or not token
            or accounts is None
            or accounts.valid_session(user_id, token) is not True
        ):
            session.pop("user_id", None)
            session.pop("session_id", None)
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return protected


@auth.get("/account")
@login_required
def account():
    """Display the protected account page."""
    return render_template("account.html")
