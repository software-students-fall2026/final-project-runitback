"""RunItBack API."""

import os

from bson import ObjectId
from flask import Flask, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from api.insights import (
    GroupAccessDenied,
    GroupNotFound,
    InvalidPeriod,
    detailed_group_insights,
)


def authenticated_actor(app):
    """Return the actor from the account integration or an HTTP error response."""
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        return None, ({"error": "invalid_authentication"}, 401)
    validator = app.extensions.get("session_validator")
    if validator is None:
        return None, ({"error": "account_unavailable"}, 503)
    actor_id = validator(authorization.removeprefix("Bearer "))
    if actor_id is None:
        return None, ({"error": "invalid_authentication"}, 401)
    return actor_id, None


def create_app(session_validator=None):
    """Create the API and share one lazy MongoDB client per application."""
    app = Flask(__name__)
    client = MongoClient(
        os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
        connect=False,
        timeoutMS=1500,
    )
    database = client[os.getenv("MONGO_DBNAME", "runitback")]
    app.extensions["mongo"] = database
    if session_validator is not None:
        app.extensions["session_validator"] = session_validator

    @app.get("/api/health")
    def health():
        """Report that the API can serve requests."""
        return {"status": "ok"}

    @app.get("/api/ready")
    def ready():
        """Check MongoDB connectivity without exposing connection details."""
        try:
            database.command("ping")
        except PyMongoError:
            return {"ready": False}, 503, {"Cache-Control": "no-store"}
        return {"ready": True}, 200, {"Cache-Control": "no-store"}

    @app.get("/api/groups/<group_id>/insights")
    def insights(group_id):
        """Summarize one member's group expenses for an optional period."""
        actor_id, authentication_error = authenticated_actor(app)
        if authentication_error is not None:
            return authentication_error
        if not ObjectId.is_valid(group_id):
            return {"error": "not_found"}, 404
        try:
            return detailed_group_insights(
                app.extensions["mongo"],
                ObjectId(group_id),
                actor_id,
                request.args.get("month"),
                request.args.get("year"),
            )
        except InvalidPeriod:
            return {"error": "invalid_period"}, 400
        except GroupNotFound:
            return {"error": "not_found"}, 404
        except GroupAccessDenied:
            return {"error": "forbidden"}, 403

    return app


if __name__ == "__main__":
    create_app().run(port=5002)
