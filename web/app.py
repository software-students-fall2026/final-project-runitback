"""RunItBack Flask application factory."""

import os
from datetime import timedelta

from flask import Flask, redirect, session, url_for

from .auth import AccountService, auth


def create_app(
    accounts: AccountService | None = None, *, secret_key: str | None = None
) -> Flask:
    """Create the application with an injected account service."""
    key = os.environ.get("SECRET_KEY") if secret_key is None else secret_key
    if not key or not key.strip():
        raise RuntimeError("SECRET_KEY is required")

    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=key,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=True,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=16384,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    app.extensions["accounts"] = accounts
    app.register_blueprint(auth)

    @app.get("/health")
    def health():
        """Report web process liveness."""
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        """Distinguish an unconfigured service from a live web process."""
        configured = accounts is not None
        return {"ready": configured}, 200 if configured else 503

    @app.get("/")
    def index():
        """Send visitors to the appropriate landing page."""
        endpoint = "auth.account" if session.get("user_id") else "auth.login"
        return redirect(url_for(endpoint))

    return app
