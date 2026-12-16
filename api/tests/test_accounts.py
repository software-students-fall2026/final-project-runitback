"""Exercise the account contract with isolated in-memory collections."""

import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.security import check_password_hash

from api.app import create_app

REGISTER = "/api/auth/register"
LOGIN = "/api/auth/login"
SESSION = "/api/auth/session"
LOGOUT = "/api/auth/logout"
DATA = {"username": "  Test_1 ", "password": "dummy password"}


class Collection:
    """Model just the Mongo operations used by accounts."""

    def __init__(self):
        self.rows = {}
        self.create_index = Mock()

    def insert_one(self, row):
        """Simulate Mongo-generated IDs and duplicate usernames."""
        if "username" in row and self.find_one({"username": row["username"]}):
            raise DuplicateKeyError("duplicate")
        key = row.setdefault("_id", ObjectId())
        self.rows[key] = row
        return SimpleNamespace(inserted_id=key)

    def find_one(self, query):
        """Match by username or by session digest and expiration."""
        if "username" in query:
            return next(
                (r for r in self.rows.values() if r["username"] == query["username"]),
                None,
            )
        row = self.rows.get(query["_id"])
        if row and row["expires_at"] > query["expires_at"]["$gt"]:
            return row
        return None

    def delete_one(self, query):
        """Missing records are successful no-ops."""
        self.rows.pop(query["_id"], None)
        return SimpleNamespace(acknowledged=True)


@pytest.fixture(name="client")
def isolated_client():
    """Require lazy setup and inject fresh collections."""
    with patch("api.app.MongoClient") as mongo:
        app = create_app()
        assert not mongo.return_value.__getitem__.return_value.mock_calls
    app.extensions["mongo"] = {"users": Collection(), "sessions": Collection()}
    return app.test_client()


def bearer(token):
    """Build a request header."""
    return {"Authorization": f"Bearer {token}"}


def test_registration(client):
    """Normalize names and store only hashes."""
    response = client.post(REGISTER, json={**DATA, "confirmation": "ignored"})
    assert response.status_code == 201 and response.cache_control.no_store
    assert set(response.json) == {"user_id", "session_id"}
    db = client.application.extensions["mongo"]
    db["users"].create_index.assert_called_once_with("username", unique=True)
    key = ObjectId(response.json["user_id"])
    user = db["users"].rows[key]
    assert set(user) == {"_id", "username", "created_at", "password_hash"}
    assert user["username"] == "test_1"
    assert check_password_hash(user["password_hash"], DATA["password"])
    token = response.json["session_id"]
    row = db["sessions"].rows[hashlib.sha256(token.encode()).hexdigest()]
    assert row["user_id"] == key and token not in str(row)
    assert row["expires_at"] - row["created_at"] == timedelta(days=1)
    assert client.post(REGISTER, json={**DATA, "username": "test_1"}).status_code == 409
    assert len(db["sessions"].rows) == 1


def test_sessions(client):
    """Login, revoke one session twice, then expire the other."""
    first = client.post(REGISTER, json=DATA).json
    login = client.post(LOGIN, json={**DATA, "username": "TEST_1"})
    assert login.status_code == 200 and login.json["user_id"] == first["user_id"]
    original = bearer(first["session_id"])
    other = bearer(login.json["session_id"])
    assert original != other
    for headers in (original, other):
        assert client.get(SESSION, headers=headers).json == {
            "user_id": first["user_id"]
        }
    for _ in range(2):
        response = client.post(LOGOUT, headers=original)
        assert response.status_code == 204 and not response.data
    assert client.get(SESSION, headers=original).status_code == 401
    assert client.get(SESSION, headers=other).status_code == 200
    rows = client.application.extensions["mongo"]["sessions"].rows
    next(iter(rows.values()))["expires_at"] = datetime.now(timezone.utc) - timedelta(
        seconds=1
    )
    assert client.get(SESSION, headers=other).status_code == 401


@pytest.mark.parametrize(
    "change",
    [{"username": name} for name in ("ab", "a" * 33, "a b", "Kevin", None, {})]
    + [
        {"password": value}
        for value in ("a" * 11, "a" * 129, False, "a" * 12 + "\ud800")
    ],
)
def test_invalid(client, change):
    """Reject invalid values before storage."""
    assert client.post(REGISTER, json={**DATA, **change}).status_code == 400
    assert client.post(LOGIN, json={**DATA, **change}).status_code == 401


def test_denials(client):
    """Reject malformed requests and bad credentials without issuing tokens."""
    assert client.post(REGISTER, json=[]).status_code == 400
    missing = client.post(LOGIN, json=DATA)
    client.post(REGISTER, json=DATA)
    wrong = client.post(LOGIN, json={**DATA, "password": "incorrect dummy"})
    assert missing.status_code == wrong.status_code == 401
    assert missing.json == wrong.json
    for headers in ({}, bearer("bad"), bearer("x" * 43)):
        assert (
            client.get(SESSION, headers=headers, json={"user_id": "fake"}).status_code
            == 401
        )
    assert client.post(LOGOUT).status_code == 401


def test_outage(client):
    """Never claim logout succeeded when the database failed."""
    db = client.application.extensions["mongo"]
    db["sessions"].delete_one = Mock(side_effect=PyMongoError("internal"))
    db["users"].create_index.side_effect = PyMongoError("internal")
    for path in (REGISTER, LOGOUT):
        response = client.post(path, json=DATA, headers=bearer("x" * 43))
        assert response.status_code == 503
        assert response.json == {"error": "account_unavailable"}


def test_unconfirmed_logout(client):
    """An unacknowledged write cannot confirm revocation."""
    sessions = client.application.extensions["mongo"]["sessions"]
    sessions.delete_one = Mock(return_value=SimpleNamespace(acknowledged=False))
    assert client.post(LOGOUT, headers=bearer("x" * 43)).status_code == 503
