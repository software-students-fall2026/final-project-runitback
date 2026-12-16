"""Connect three registered local accounts while Groups is being integrated."""

from datetime import datetime, timezone
import os
import sys

from bson import ObjectId

from api.app import create_app
from api.groups import new_code


def seed_group(database, usernames):
    """Make one Dinner group. Never create accounts or change existing membership."""
    names = [value.strip().lower() for value in usernames]
    if len(names) != 3 or len(set(names)) != 3:
        raise ValueError("Specify three different registered usernames.")
    users = database.users.find({"username": {"$in": names}}, {"username": 1})
    ids = {row["username"]: row["_id"] for row in users}
    if set(ids) != set(names):
        raise ValueError("Sign up all three users before creating Dinner.")
    members = [ids[name] for name in names]
    group = database.groups.find_one_and_update(
        {"name": "Dinner", "owner_id": members[0], "member_ids": members},
        {
            "$setOnInsert": {
                "_id": ObjectId(),
                "invite_code": new_code(),
                "ledger_version": 0,
                "created_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
        return_document=True,
    )
    return str(group["_id"])


if __name__ == "__main__":
    if os.getenv("RUNITBACK_LOCAL_SEED") != "1":
        sys.exit("Only enabled for local Compose.")
    try:
        seed_group(create_app().extensions["mongo"], sys.argv[1:])
    except ValueError as error:
        sys.exit(str(error))
    print("Dinner is ready under Your groups.")
