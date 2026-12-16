"""Exercise group rules with in-memory collections and controlled sessions."""

import copy
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from bson import ObjectId
from flask import abort, make_response, request
from pymongo.errors import DuplicateKeyError, PyMongoError

from api.app import create_app
from api.groups import CODE_ALPHABET, CODE_LENGTH

DINNER = json.loads(
    (Path(__file__).parents[2] / "tests/dinner.json").read_text(encoding="utf-8")
)
USERS = {row["username"]: ObjectId(row["id"]) for row in DINNER["users"]}
ALEX, BEA, CAM = USERS.values()


class Groups:
    """Model the MongoDB operations used by groups."""

    def __init__(self):
        self.rows = []
        self.create_index = Mock()

    def insert_one(self, row):
        """Enforce the unique invite code."""
        if any(saved["invite_code"] == row["invite_code"] for saved in self.rows):
            raise DuplicateKeyError("duplicate")
        row["_id"] = ObjectId()
        self.rows.append(copy.deepcopy(row))

    def find(self, query):
        """Match ObjectIds exactly, so a string ID would find nothing."""
        found = [row for row in self.rows if query["member_ids"] in row["member_ids"]]
        cursor = Mock()
        cursor.sort.side_effect = lambda key, order: sorted(
            found, key=lambda row: row[key], reverse=order == -1
        )
        return cursor

    def find_one_and_update(self, query, update, return_document):
        """Rename for a member, or add someone who is not a member yet."""
        assert return_document is True
        if "$set" in update:
            for row in self.rows:
                if (
                    row["_id"] == query["_id"]
                    and query["member_ids"] in row["member_ids"]
                ):
                    row.update(update["$set"])
                    return row
            return None
        actor = query["member_ids"]["$ne"]
        assert update["$push"] == {"member_ids": actor}
        for row in self.rows:
            if row["invite_code"] == query["invite_code"]:
                if actor in row["member_ids"]:
                    return None
                row["member_ids"].append(actor)
                row["ledger_version"] += update["$inc"]["ledger_version"]
                return row
        return None

    def find_one(self, query):
        """Return a group that the actor already belongs to."""
        for row in self.rows:
            if (
                row["invite_code"] == query["invite_code"]
                and query["member_ids"] in row["member_ids"]
            ):
                return row
        return None


def require_session():
    """Test-only validator: the bearer token is the username."""
    name = request.headers.get("Authorization", "").removeprefix("Bearer ")
    if name not in USERS:
        abort(make_response({"error": "invalid_session"}, 401))
    return USERS[name]


@pytest.fixture(name="database")
def database_fixture():
    """Provide sample users and an empty group collection."""
    users = Mock()
    users.find.side_effect = lambda query, _fields: [
        {"_id": key, "username": name}
        for name, key in USERS.items()
        if key in query["_id"]["$in"]
    ]
    return {"users": users, "groups": Groups()}


@pytest.fixture(name="call")
def call_fixture(database):
    """Send a request as one of the sample users."""
    with patch("api.app.MongoClient"), patch(
        "api.app.require_session", require_session
    ):
        app = create_app()
    app.extensions["mongo"] = database
    client = app.test_client()

    def call(user, method, path="", **kwargs):
        headers = {"Authorization": f"Bearer {user}"}
        return client.open(
            f"/api/groups{path}", method=method, headers=headers, **kwargs
        )

    return call


def test_create(call, database):
    """Store references as ObjectIds and return them as strings."""
    response = call("alex", "POST", json={"name": " Dinner ", "owner_id": str(BEA)})
    assert response.status_code == 201 and response.cache_control.no_store
    saved = database["groups"].rows[0]
    assert saved["owner_id"] == ALEX and saved["member_ids"] == [ALEX]
    assert isinstance(saved["owner_id"], ObjectId)
    assert isinstance(saved["member_ids"][0], ObjectId)
    body = response.json
    assert body["id"] == str(saved["_id"]) and body["name"] == "Dinner"
    assert body["owner_id"] == str(ALEX) and body["member_ids"] == [str(ALEX)]
    assert body["members"] == [{"id": str(ALEX), "username": "alex"}]
    assert body["created_at"].endswith("Z")
    assert len(body["invite_code"]) == CODE_LENGTH
    assert set(body["invite_code"]) <= set(CODE_ALPHABET)
    database["groups"].create_index.assert_any_call("invite_code", unique=True)


def test_list_only_own_groups(call):
    """Newest first, without revealing groups to outsiders."""
    for hour, name in enumerate(("First", "Second")):
        with patch("api.groups.datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 15, hour)
            call("alex", "POST", json={"name": name})
    assert [group["name"] for group in call("alex", "GET").json] == ["Second", "First"]
    assert call("bea", "GET").json == []


def test_join(call, database):
    """Codes ignore case and spaces, and joining twice adds one membership."""
    code = call("alex", "POST", json={"name": "Dinner"}).json["invite_code"]
    for value in (code, f" {code.lower()} "):
        response = call("bea", "POST", "/join", json={"invite_code": value})
        assert response.status_code == 200
        assert response.json["member_ids"] == [str(ALEX), str(BEA)]
    call("cam", "POST", "/join", json={"invite_code": code})
    assert database["groups"].rows[0]["member_ids"] == [ALEX, BEA, CAM]
    assert database["groups"].rows[0]["owner_id"] == ALEX
    # Only the two new memberships make financial writes recheck the group.
    assert database["groups"].rows[0]["ledger_version"] == 2
    assert len(call("bea", "GET").json) == 1


@pytest.mark.parametrize("name", ["", "  ", "a" * 61, "a\nb", "a\ud800", None, 5, []])
def test_invalid_name(call, database, name):
    """Reject names before storage."""
    response = call("alex", "POST", json={"name": name})
    assert (response.status_code, response.json) == (400, {"error": "invalid_name"})
    assert call("alex", "POST", data="not json").status_code == 400
    assert not database["groups"].rows


def test_rename(call, database):
    """Any member can rename the group, and nothing else about it changes."""
    group = call("alex", "POST", json={"name": "Dinner"}).json
    call("bea", "POST", "/join", json={"invite_code": group["invite_code"]})
    before = copy.deepcopy(database["groups"].rows[0])
    body = {"name": " Friday dinner ", "owner_id": str(BEA), "member_ids": []}
    response = call("bea", "PATCH", f"/{group['id']}", json=body)
    assert response.status_code == 200 and response.json["name"] == "Friday dinner"
    assert database["groups"].rows[0] == {**before, "name": "Friday dinner"}


def test_rename_refusals(call, database):
    """Outsiders, bad names and unknown groups change nothing."""
    path = "/" + call("alex", "POST", json={"name": "Dinner"}).json["id"]
    for user, target, name, expected in (
        ("bea", path, "Mine", (403, "forbidden")),
        ("alex", f"/{ObjectId()}", "Mine", (403, "forbidden")),
        ("alex", "/invalid", "Mine", (404, "not_found")),
        ("alex", path, "  ", (400, "invalid_name")),
        ("nobody", path, "Mine", (401, "invalid_session")),
    ):
        response = call(user, "PATCH", target, json={"name": name})
        assert (response.status_code, response.json["error"]) == expected
    assert database["groups"].rows[0]["name"] == "Dinner"


@pytest.mark.parametrize("code", ["", "SHORT", "A" * 11, "O" * 10, None, {"$ne": 1}])
def test_invalid_code(call, code):
    """Reject malformed codes, including query operators."""
    response = call("bea", "POST", "/join", json={"invite_code": code})
    assert (response.status_code, response.json) == (400, {"error": "invalid_invite"})


def test_unknown_code(call):
    """A well-formed code that matches nothing is a missing record."""
    response = call("bea", "POST", "/join", json={"invite_code": "A" * 10})
    assert (response.status_code, response.json) == (404, {"error": "invite_not_found"})


def test_session_required(call, database):
    """Reject every route before reading or writing groups."""
    call("alex", "POST", json={"name": "Dinner"})
    code = database["groups"].rows[0]["invite_code"]
    assert call("nobody", "GET").status_code == 401
    assert call("nobody", "POST", json={"name": "Other"}).status_code == 401
    joined = call("nobody", "POST", "/join", json={"invite_code": code})
    assert joined.status_code == 401
    assert database["groups"].rows[0]["member_ids"] == [ALEX]
    assert len(database["groups"].rows) == 1


def test_code_collision(call, database):
    """Draw again on a collision, and give up cleanly if it keeps happening."""
    with patch("api.groups.new_code", side_effect=["A" * 10, "A" * 10, "B" * 10]):
        call("alex", "POST", json={"name": "First"})
        second = call("alex", "POST", json={"name": "Second"})
    assert second.json["invite_code"] == "B" * 10
    with patch("api.groups.new_code", return_value="A" * 10):
        assert call("alex", "POST", json={"name": "Third"}).status_code == 503
    assert len(database["groups"].rows) == 2


def test_outage(call, database):
    """Keep database details out of the response."""
    database["groups"].create_index.side_effect = PyMongoError("internal detail")
    response = call("alex", "POST", json={"name": "Dinner"})
    assert response.status_code == 503
    assert response.json == {"error": "service_unavailable"}
