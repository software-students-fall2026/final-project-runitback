"""Add the shared example's users and group to a development database.

Run `python -m api.seed` with RUNITBACK_LOCAL_SEED=1. It is safe to run again.
Set SEED_PASSWORD to choose the sample users' password, with 12-128 characters.
Otherwise, each run generates and prints a new one.
"""

import os
import secrets
import sys
from datetime import datetime, timezone

from bson import ObjectId
from werkzeug.security import generate_password_hash

from api.app import create_app
from api.groups import ensure_indexes, new_code

# These match tests/dinner.json, which is not included in the API image.
USERS = {
    ObjectId("000000000000000000000001"): "alex",
    ObjectId("000000000000000000000002"): "bea",
    ObjectId("000000000000000000000003"): "cam",
}
GROUP_ID = ObjectId("000000000000000000000004")
GROUP_NAME = "Dinner"


def seed(database, password):
    """Reset the sample passwords and keep any existing group unchanged."""
    now = datetime.now(timezone.utc)
    database["users"].create_index("username", unique=True)
    for user_id, username in USERS.items():
        database["users"].update_one(
            {"_id": user_id},
            {
                "$set": {"password_hash": generate_password_hash(password)},
                "$setOnInsert": {"username": username, "created_at": now},
            },
            upsert=True,
        )
    ensure_indexes(database["groups"])
    database["groups"].update_one(
        {"_id": GROUP_ID},
        {
            "$setOnInsert": {
                "name": GROUP_NAME,
                "owner_id": next(iter(USERS)),
                "member_ids": list(USERS),
                "invite_code": new_code(),
                "ledger_version": 0,
                "created_at": now,
            }
        },
        upsert=True,
    )
    return database["groups"].find_one({"_id": GROUP_ID})["invite_code"]


def main():
    """Seed the database configured for the API."""
    if os.getenv("RUNITBACK_LOCAL_SEED") != "1":
        sys.exit("Set RUNITBACK_LOCAL_SEED=1. Never seed a public database.")
    password = os.getenv("SEED_PASSWORD") or secrets.token_urlsafe(12)
    if not 12 <= len(password) <= 128:
        sys.exit("SEED_PASSWORD needs 12-128 characters to work at login.")
    code = seed(create_app().extensions["mongo"], password)
    print(f"Users: {', '.join(USERS.values())}")
    print(f"Password: {password}")
    print(f"{GROUP_NAME} invite code: {code}")


if __name__ == "__main__":
    main()
