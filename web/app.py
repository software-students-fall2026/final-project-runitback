"""RunItBack web application."""

import os

import requests
from flask import Flask, render_template


def _probe(url):
    """Return the API response, treating transport and JSON failures as unknown."""
    try:
        response = requests.get(url, timeout=2, allow_redirects=False)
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


def create_app():
    """Create the web application."""
    app = Flask(__name__)
    api_url = os.getenv("API_URL", "http://127.0.0.1:5002").rstrip("/")
    app.config["API_URL"] = api_url

    @app.get("/health")
    def health():
        """Report web process liveness."""
        return {"status": "ok"}

    @app.get("/")
    def index():
        """Check the API on each page load."""
        connected = _probe(f"{api_url}/api/health") == (200, {"status": "ok"})
        database = _database_status(api_url) if connected else "Unknown"
        return render_template("index.html", connected=connected, database=database)

    return app


if __name__ == "__main__":
    create_app().run(port=5001)
