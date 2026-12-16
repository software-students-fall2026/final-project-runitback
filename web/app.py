"""RunItBack web application."""

import os

import requests
from flask import Flask, render_template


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
        try:
            response = requests.get(
                f"{api_url}/api/health", timeout=2, allow_redirects=False
            )
            expected = {"status": "ok"}
            connected = response.status_code == 200 and response.json() == expected
        except requests.RequestException:
            connected = False

        return render_template("index.html", connected=connected)

    return app


if __name__ == "__main__":
    create_app().run(port=5001)
