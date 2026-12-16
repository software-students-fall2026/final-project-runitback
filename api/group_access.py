"""Read existing groups for signed-in members. Group mutations belong to Groups."""

from bson import ObjectId
from flask import Blueprint, abort, current_app, make_response, request

from api.accounts import session as check_session
from api.insights import (
    GroupAccessDenied,
    GroupNotFound,
    InvalidPeriod,
    detailed_group_insights,
)

groups = Blueprint("groups", __name__, url_prefix="/api/groups")


def require_session():
    """Mihir's validator checks the bearer digest and expiry on every request."""
    result = check_session()
    if isinstance(result, tuple):
        abort(make_response(*result))
    return ObjectId(result["user_id"])


def require_member(group_id, actor):
    """Never use the group context supplied by the browser."""
    return (
        current_app.extensions["mongo"].groups.find_one(
            {"_id": group_id, "member_ids": actor}, {"_id": 1}
        )
        is not None
    )


@groups.get("")
def accessible_groups():
    """Return only the groups this member can open."""
    actor = require_session()
    rows = (
        current_app.extensions["mongo"]
        .groups.find({"member_ids": actor}, {"name": 1})
        .sort("name", 1)
    )
    return [{"id": str(row["_id"]), "name": row["name"]} for row in rows]


@groups.get("/<group_id>")
def group_context(group_id):
    """Supply the public member names used by the three group pages."""
    actor = require_session()
    if not ObjectId.is_valid(group_id):
        return {"error": "not_found"}, 404
    database = current_app.extensions["mongo"]
    row = database.groups.find_one({"_id": ObjectId(group_id), "member_ids": actor})
    if row is None:
        return {"error": "forbidden"}, 403
    members = row["member_ids"]
    people = database.users.find({"_id": {"$in": members}}, {"username": 1})
    return {
        "id": str(row["_id"]),
        "name": row["name"],
        "owner_id": str(row["owner_id"]),
        "member_ids": list(map(str, members)),
        "names": {str(user["_id"]): user["username"] for user in people},
    }


@groups.get("/<group_id>/insights")
def insights(group_id):
    """Use Linh's authorized calculations with the same session as balances."""
    actor = require_session()
    if not ObjectId.is_valid(group_id):
        return {"error": "not_found"}, 404
    try:
        return detailed_group_insights(
            current_app.extensions["mongo"],
            ObjectId(group_id),
            actor,
            request.args.get("month"),
            request.args.get("year"),
        )
    except InvalidPeriod:
        return {"error": "invalid_period"}, 400
    except GroupNotFound:
        return {"error": "not_found"}, 404
    except GroupAccessDenied:
        return {"error": "forbidden"}, 403
