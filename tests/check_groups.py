"""Check stored group types and concurrent joins against a real MongoDB.

Run `MONGO_URI=... python -m tests.check_groups` from the repository root. It
uses a new, randomly named database and removes only that database.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from bson import ObjectId
from flask import request

from api.app import create_app
from api.groups import create_group_blueprint
from api.seed import GROUP_ID, USERS, seed


def check_types(groups):
    """Read the stored BSON types, not PyMongo's converted values."""
    for kind, count in (("string", 0), ("objectId", 2)):
        for field in ("owner_id", "member_ids"):
            assert groups.count_documents({field: {"$type": kind}}) == count


def main():
    """Seed twice, then create, list and join groups through HTTP routes."""
    with patch.dict(os.environ, MONGO_DBNAME=f"check_groups_{uuid4().hex}"):
        app = create_app()
    database = app.extensions["mongo"]
    app.register_blueprint(
        create_group_blueprint(lambda: ObjectId(request.headers["X-Test-User"]))
    )

    def call(user, method, path="", data=None):
        with app.test_client() as client:
            headers = {"X-Test-User": str(user)}
            return client.open(
                f"/api/groups{path}", method=method, headers=headers, json=data
            )

    alex, bea, _cam = USERS
    try:
        code = seed(database, "dummy password")
        assert seed(database, "dummy password") == code
        assert database.users.count_documents({}) == 3
        assert [group["id"] for group in call(bea, "GET").json] == [str(GROUP_ID)]

        created = call(alex, "POST", data={"name": "Trip"}).json
        joiners = [bea] * 5 + [ObjectId() for _ in range(15)]
        with ThreadPoolExecutor(8) as pool:
            results = pool.map(
                lambda user: call(user, "POST", "/join", created), joiners
            )
            assert all(result.status_code == 200 for result in results)
        members = database.groups.find_one({"name": "Trip"})["member_ids"]
        assert set(members) == {alex, *joiners} and len(members) == 17

        check_types(database.groups)
        names = [group["name"] for group in call(alex, "GET").json]
        assert names == ["Trip", "Dinner"]
        assert call(ObjectId(), "GET").json == []
    finally:
        database.client.drop_database(database.name)
    print("Group storage checks passed.")


if __name__ == "__main__":
    main()
