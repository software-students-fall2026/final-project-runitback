"""Protect a feature route outside the accounts blueprint with the shared helper."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from bson import ObjectId
from flask import Blueprint, request
from pymongo.errors import PyMongoError

from api.accounts import require_session
from api.tests.test_accounts import (
    DATA,
    LOGOUT,
    REGISTER,
    SESSION,
    bearer,
    isolated_client,
)

__all__ = ["isolated_client"]
FEATURE = "/api/feature"


@pytest.fixture(name="feature")
def feature_fixture(client):
    """Record the actor that a separate feature blueprint receives."""
    actors = []
    routes = Blueprint("feature", __name__)

    @routes.post(FEATURE)
    def protected():
        actors.append(require_session())
        return {"user_id": str(actors[-1]), "body": request.get_json(silent=True)}

    client.application.register_blueprint(routes)
    return client, actors


def test_valid_session(feature):
    """Return the stored ObjectId, whatever identity the request claims."""
    client, actors = feature
    account = client.post(REGISTER, json=DATA).json
    fake = str(ObjectId())
    response = client.post(
        f"{FEATURE}?user_id={fake}",
        json={"user_id": fake},
        headers=bearer(account["session_id"]),
    )
    assert response.status_code == 200
    assert response.json["user_id"] == account["user_id"] != fake
    assert isinstance(actors[0], ObjectId)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": ""},
        {"Authorization": "Basic " + "x" * 43},
        {"Authorization": "x" * 43},
        bearer("short"),
        bearer("x" * 44),
        bearer("x" * 43),
    ],
)
def test_invalid_session(feature, headers):
    """Missing, malformed and unknown tokens never reach the feature."""
    client, actors = feature
    response = client.post(FEATURE, headers=headers, json={"user_id": "fake"})
    assert (response.status_code, response.json) == (401, {"error": "invalid_session"})
    assert response.cache_control.no_store
    assert not actors


def test_revoked_and_expired(feature):
    """Check both on every request, before MongoDB removes expired records."""
    client, actors = feature
    revoked = bearer(client.post(REGISTER, json=DATA).json["session_id"])
    assert client.post(FEATURE, headers=revoked).status_code == 200
    assert client.post(LOGOUT, headers=revoked).status_code == 204
    assert client.post(FEATURE, headers=revoked).status_code == 401

    other = client.post(REGISTER, json={**DATA, "username": "other"}).json
    expired = bearer(other["session_id"])
    assert client.post(FEATURE, headers=expired).status_code == 200
    rows = client.application.extensions["mongo"]["sessions"].rows
    for row in rows.values():
        row["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert client.post(FEATURE, headers=expired).status_code == 401
    assert len(actors) == 2


def test_outage(feature):
    """A database failure is never reported as a bad session or a crash."""
    client, actors = feature
    sessions = client.application.extensions["mongo"]["sessions"]
    sessions.find_one = Mock(side_effect=PyMongoError("internal detail"))
    for response in (
        client.get(SESSION, headers=bearer("x" * 43)),
        client.post(FEATURE, headers=bearer("x" * 43)),
    ):
        assert response.status_code == 503
        assert response.json == {"error": "account_unavailable"}
        assert response.cache_control.no_store
    assert not actors
