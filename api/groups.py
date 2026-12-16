"""Group creation, listing, renaming and invitations."""

import secrets
import unicodedata
from datetime import datetime, timezone

from bson import ObjectId
from flask import Blueprint, current_app, request
from pymongo import DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

# Leave out characters that are easy to confuse when a code is read aloud.
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 10
NAME_LENGTH = 60


def new_code():
    """Generate an unguessable code that is short enough to type."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _name(value):
    """Return the trimmed name, or None if it cannot be stored and displayed."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not 1 <= len(value) <= NAME_LENGTH:
        return None
    if any(unicodedata.category(char) in ("Cc", "Cs") for char in value):
        return None
    return value


def _code(value):
    """Accept a code in either case, or None if it cannot be a code."""
    if not isinstance(value, str):
        return None
    value = value.strip().upper()
    if len(value) != CODE_LENGTH or not set(value) <= set(CODE_ALPHABET):
        return None
    return value


def ensure_indexes(groups):
    """Keep codes unique and membership lookups indexed."""
    groups.create_index("invite_code", unique=True)
    groups.create_index("member_ids")


def _insert(groups, name, owner_id):
    """Draw another code in the unlikely event that one is already in use."""
    for attempt in range(3):
        now = datetime.now(timezone.utc)
        group = {
            "name": name,
            "owner_id": owner_id,
            "member_ids": [owner_id],
            "invite_code": new_code(),
            "ledger_version": 0,
            "created_at": now.replace(microsecond=now.microsecond // 1000 * 1000),
        }
        try:
            groups.insert_one(group)
            return group
        except DuplicateKeyError:
            if attempt == 2:
                raise
    return None


def _serialize(database, groups):
    """Return public groups, looking up every member's username once."""
    ids = {member for group in groups for member in group["member_ids"]}
    users = database["users"].find({"_id": {"$in": sorted(ids)}}, {"username": 1})
    names = {user["_id"]: user["username"] for user in users}
    return [
        {
            "id": str(group["_id"]),
            "name": group["name"],
            "owner_id": str(group["owner_id"]),
            "member_ids": [str(member) for member in group["member_ids"]],
            "members": [
                {"id": str(member), "username": names[member]}
                for member in group["member_ids"]
                if member in names
            ],
            "invite_code": group["invite_code"],
            "created_at": group["created_at"]
            .replace(tzinfo=None)
            .isoformat(timespec="milliseconds")
            + "Z",
        }
        for group in groups
    ]


def create_group_blueprint(require_session):
    """The validator returns an authenticated ObjectId or ends the request."""
    routes = Blueprint("groups", __name__, url_prefix="/api/groups")

    @routes.errorhandler(PyMongoError)
    def unavailable(_error):
        return {"error": "service_unavailable"}, 503

    @routes.after_request
    def prevent_caching(response):
        response.cache_control.no_store = True
        return response

    @routes.post("")
    def create():
        actor = require_session()
        name = _name(_body().get("name"))
        if name is None:
            return {"error": "invalid_name"}, 400
        database = current_app.extensions["mongo"]
        ensure_indexes(database["groups"])
        group = _insert(database["groups"], name, actor)
        return _serialize(database, [group])[0], 201

    @routes.get("")
    def index():
        actor = require_session()
        database = current_app.extensions["mongo"]
        rows = database["groups"].find({"member_ids": actor})
        return _serialize(database, list(rows.sort("created_at", DESCENDING)))

    @routes.patch("/<group_id>")
    def rename(group_id):
        actor = require_session()
        if not ObjectId.is_valid(group_id):
            return {"error": "not_found"}, 404
        name = _name(_body().get("name"))
        if name is None:
            return {"error": "invalid_name"}, 400
        database = current_app.extensions["mongo"]
        # Check membership in the write itself, so a former member can't rename.
        group = database["groups"].find_one_and_update(
            {"_id": ObjectId(group_id), "member_ids": actor},
            {"$set": {"name": name}},
            return_document=ReturnDocument.AFTER,
        )
        if group is None:
            return {"error": "forbidden"}, 403
        return _serialize(database, [group])[0]

    @routes.post("/join")
    def join():
        actor = require_session()
        code = _code(_body().get("invite_code"))
        if code is None:
            return {"error": "invalid_invite"}, 400
        database = current_app.extensions["mongo"]
        # One atomic write makes joining twice, or alongside others, safe. The
        # new version makes expense and payment writes recheck the membership.
        group = database["groups"].find_one_and_update(
            {"invite_code": code, "member_ids": {"$ne": actor}},
            {"$push": {"member_ids": actor}, "$inc": {"ledger_version": 1}},
            return_document=ReturnDocument.AFTER,
        ) or database["groups"].find_one({"invite_code": code, "member_ids": actor})
        if group is None:
            return {"error": "invite_not_found"}, 404
        return _serialize(database, [group])[0]

    return routes
