"""RunItBack API."""

from flask import Flask


def create_app():
    """Create the API with its health endpoint."""
    app = Flask(__name__)

    @app.get("/api/health")
    def health():
        """Report that the API can serve requests."""
        return {"status": "ok"}

    return app


if __name__ == "__main__":
    create_app().run(port=5002)
