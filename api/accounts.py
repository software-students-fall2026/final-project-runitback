"""Account endpoints and revocable bearer sessions."""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, current_app, make_response, request
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.security import check_password_hash, generate_password_hash

accounts = Blueprint("accounts", __name__, url_prefix="/api/auth")


@accounts.errorhandler(PyMongoError)
def unavailable(_error):
    """Keep database details out of responses."""
    return {"error": "account_unavailable"}, 503


@accounts.after_request
def prevent_caching(response):
    """Avoid caching credentials or session status."""
    response.cache_control.no_store = True
    return response


def _credentials():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None
    name, password = data.get("username"), data.get("password")
    if not isinstance(name, str) or not name.isascii():
        return None
    name = name.strip().lower()
    if not re.fullmatch("[a-z0-9_]{3,32}", name):
        return None
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        return None
    if re.search(r"[\ud800-\udfff]", password):
        return None
    return name, password


def _digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _bearer():
    auth = request.headers.get("Authorization", "")
    match = re.fullmatch(r"Bearer +([A-Za-z0-9_-]{43})", auth, re.ASCII | re.I)
    return _digest(match[1]) if match else None


def _end_request(code, status):
    """Stop any route with the same uncached error, whatever its blueprint."""
    response = make_response({"error": code}, status)
    response.cache_control.no_store = True
    abort(response)


def require_session():
    """Return the signed-in user's ObjectId, or end the request.

    Every protected API route can call this. It answers 401 for a missing,
    invalid, expired or revoked session and 503 when MongoDB cannot confirm one.
    Callers still check group membership and permissions themselves.
    """
    digest = _bearer()
    if not digest:
        _end_request("invalid_session", 401)
    try:
        # Check expiry here because MongoDB removes expired records with a delay.
        record = current_app.extensions["mongo"]["sessions"].find_one(
            {"_id": digest, "expires_at": {"$gt": datetime.now(timezone.utc)}}
        )
    except PyMongoError:
        _end_request("account_unavailable", 503)
    if not record:
        _end_request("invalid_session", 401)
    return record["user_id"]


def _issue(user_id):
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    sessions = current_app.extensions["mongo"]["sessions"]
    sessions.create_index("expires_at", expireAfterSeconds=0)
    sessions.insert_one(
        {
            "_id": _digest(token),
            "user_id": user_id,
            "created_at": now,
            "expires_at": now + timedelta(days=1),
        }
    )
    return {"user_id": str(user_id), "session_id": token}


@accounts.post("/register")
def register():
    """Create a unique user and sign them in."""
    pair = _credentials()
    if not pair:
        return {"error": "invalid_input"}, 400
    name, password = pair
    users = current_app.extensions["mongo"]["users"]
    users.create_index("username", unique=True)
    try:
        result = users.insert_one(
            {
                "username": name,
                "password_hash": generate_password_hash(password),
                "created_at": datetime.now(timezone.utc),
            }
        )
    except DuplicateKeyError:
        return {"error": "username_taken"}, 409
    return _issue(result.inserted_id), 201


@accounts.post("/login")
def login():
    """Issue an independent session for valid credentials."""
    pair = _credentials()
    if pair:
        name, password = pair
        user = current_app.extensions["mongo"]["users"].find_one({"username": name})
        if user and check_password_hash(user["password_hash"], password):
            return _issue(user["_id"])
    return {"error": "invalid_credentials"}, 401


@accounts.get("/session")
def session():
    """Report the user that the shared check identifies."""
    return {"user_id": str(require_session())}


@accounts.post("/logout")
def logout():
    """Delete only the presented session, allowing retries."""
    digest = _bearer()
    if not digest:
        return {"error": "invalid_session"}, 401
    result = current_app.extensions["mongo"]["sessions"].delete_one({"_id": digest})
    if not result.acknowledged:
        return {"error": "account_unavailable"}, 503
    return "", 204
