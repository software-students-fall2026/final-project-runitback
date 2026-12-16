"""Read one group for its members. See api/groups.py for lists and invitations."""

from bson import ObjectId
from flask import Blueprint, current_app, request

from api.accounts import require_session
from api.insights import (
    GroupAccessDenied,
    GroupNotFound,
    InvalidPeriod,
    detailed_group_insights,
)

group_access = Blueprint("group_access", __name__, url_prefix="/api/groups")


def require_member(group_id, actor):
    """Never use the group context supplied by the browser."""
    return (
        current_app.extensions["mongo"].groups.find_one(
            {"_id": group_id, "member_ids": actor}, {"_id": 1}
        )
        is not None
    )


@group_access.get("/<group_id>")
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


@group_access.get("/<group_id>/insights")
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
