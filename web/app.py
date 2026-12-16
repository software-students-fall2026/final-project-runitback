"""RunItBack web application."""

import os

import requests
from flask import Flask, render_template, request


def create_app(insights_client=None, token_provider=None):
    """Create the web application."""
    app = Flask(__name__)
    api_url = os.getenv("API_URL", "http://127.0.0.1:5002").rstrip("/")

    def request_insights(group_id, token, month=None, year=None):
        """Call the protected API only with a token supplied by auth integration."""
        params = {
            key: value for key, value in {"month": month, "year": year}.items() if value
        }
        response = requests.get(
            f"{api_url}/api/groups/{group_id}/insights",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=2,
            allow_redirects=False,
        )
        response.raise_for_status()
        return response.json()

    insights_client = insights_client or request_insights
    token_provider = token_provider or (lambda: None)

    @app.get("/health")
    def health():
        """Report web process liveness."""
        return {"status": "ok"}

    @app.get("/")
    def index():
        """Check the API on each page load."""
        try:
            response = requests.get(
                f"{api_url}/api/health", timeout=2, allow_redirects=False
            )
            expected = {"status": "ok"}
            connected = response.status_code == 200 and response.json() == expected
        except requests.RequestException:
            connected = False

        return render_template("index.html", connected=connected)

    @app.get("/groups/<group_id>/insights")
    def insights_dashboard(group_id):
        """Render the Insights dashboard without fabricating an authenticated user."""
        token = token_provider()
        month = request.args.get("month")
        year = request.args.get("year")
        if month and year:
            return (
                render_template(
                    "insights.html",
                    error="Choose either a month or a year.",
                    insights=None,
                    month=month,
                    year=year,
                ),
                400,
            )
        if token is None:
            return render_template(
                "insights.html",
                error="Sign in through the account service to view Insights.",
                insights=None,
                month=month,
                year=year,
            )
        try:
            insights = insights_client(group_id, token, month, year)
        except requests.RequestException:
            return (
                render_template(
                    "insights.html",
                    error="Insights are temporarily unavailable. Try again shortly.",
                    insights=None,
                    month=month,
                    year=year,
                ),
                503,
            )
        return render_template(
            "insights.html", insights=insights, error=None, month=month, year=year
        )

    return app


if __name__ == "__main__":
    create_app().run(port=5001)
