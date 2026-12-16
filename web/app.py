"""RunItBack Flask application factory."""

import os
from datetime import timedelta

from flask import Flask, redirect, session, url_for

from .auth import AccountService, register_auth


def create_app(
    accounts: AccountService | None = None, *, secret_key: str | None = None
) -> Flask:
    """Create the application with an injected account service."""
    key = os.environ.get("SECRET_KEY") if secret_key is None else secret_key
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=key,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=True,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=16384,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    register_auth(app, accounts)

    @app.get("/")
    def index():
        """Send visitors to the appropriate landing page."""
        endpoint = "auth.account" if session.get("user_id") else "auth.login"
        return redirect(url_for(endpoint))

    return app
