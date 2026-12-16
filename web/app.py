"""RunItBack web application. All data passes through the authenticated API."""

import os
from datetime import timedelta

import requests
from flask import Flask, redirect, render_template, session, url_for

from web.account_client import AccountClient
from web.auth import login_required, register_auth
from web.balance_pages import create_balance_pages
from web.expense_pages import create_expense_pages
from web.group_pages import pages, require_group

_DEFAULT = object()


def _probe(url):
    """Return the API response, treating transport and JSON failures as unknown.

    The API can take two seconds to report a database outage, so wait longer.
    """
    try:
        response = requests.get(url, timeout=3, allow_redirects=False)
        return response.status_code, response.json()
    except requests.RequestException:
        return None, None


def _database_status(api_url):
    """Only a matching readiness status and boolean establish database state."""
    status, body = _probe(f"{api_url}/api/ready")
    ready = body.get("ready") if isinstance(body, dict) else None
    if status == 200 and ready is True:
        return "Ready"
    if status == 503 and ready is False:
        return "Unavailable"
    return "Unknown"


def format_cents(cents):
    """Format integer cents without floating-point rounding."""
    sign = "-" if cents < 0 else ""
    dollars, remainder = divmod(abs(cents), 100)
    return f"{sign}${dollars}.{remainder:02d}"


def create_app(accounts=_DEFAULT, *, secret_key=None):
    """Configure the real account adapter unless the caller injects a test service."""
    app = Flask(__name__)
    app.jinja_env.filters["money"] = format_cents
    api_url = os.getenv("API_URL", "http://127.0.0.1:5002").rstrip("/")
    app.config.update(
        API_URL=api_url,
        SECRET_KEY=os.getenv("SECRET_KEY") if secret_key is None else secret_key,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=os.getenv("RUNITBACK_LOCAL_HTTP") != "1",
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=16384,
    )
    register_auth(app, AccountClient(api_url) if accounts is _DEFAULT else accounts)
    app.register_blueprint(pages)
    app.jinja_env.globals["group_navigation"] = True
    app.register_blueprint(create_balance_pages(require_group, login_required))
    expenses = create_expense_pages(require_group)

    @expenses.before_request
    @login_required
    def guard_expenses():
        """Check the login and the form token before dispatching expense handlers."""
        return None

    app.register_blueprint(expenses)

    @app.after_request
    def prevent_caching(response):
        response.cache_control.no_store = True
        return response

    @app.get("/")
    def index():
        """Send visitors to the appropriate landing page."""
        return redirect(
            url_for("auth.account" if session.get("user_id") else "auth.login")
        )

    @app.get("/status")
    def status():
        """Keep the foundation connectivity check separate from the login page."""
        connected = _probe(f"{api_url}/api/health") == (200, {"status": "ok"})
        database = _database_status(api_url) if connected else "Unknown"
        return render_template("index.html", connected=connected, database=database)

    return app


if __name__ == "__main__":
    create_app().run(port=5001)
