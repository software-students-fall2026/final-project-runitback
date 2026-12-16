"""Exercise the HTTP contracts with controlled identities and group records."""

import json
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest
from bson import ObjectId
from flask import abort, make_response
from pymongo.errors import DuplicateKeyError, NetworkTimeout, PyMongoError

from api.app import create_app
from api.expense_routes import create_expense_blueprint
from api.expense_store import prepare_expense

DINNER = json.loads(
    (Path(__file__).resolve().parents[2] / "tests/dinner.json").read_text(
        encoding="utf-8"
    )
)
DATA = DINNER["expense_request"]
A, B, C = map(ObjectId, DINNER["group"]["member_ids"])
GROUP = ObjectId(DINNER["group"]["id"])
BILL = ObjectId(DINNER["expense"]["id"])
LIST = f"/api/groups/{GROUP}/expenses"
ITEM = f"/api/expenses/{BILL}"
EDIT = {"amount_cents": 1100, "expected_version": 1}
DELETE = {"expected_version": 1}


@pytest.fixture(name="context")
def expense_context():
    """Only this app registers the blueprint. No bearer tokens are involved."""
    app = create_app(register_expenses=False)
    app.extensions["mongo"].client.close()
    db = Mock()
    db.client.start_session.return_value = nullcontext("snapshot")
    app.extensions["mongo"] = db
    db.groups.find_one.return_value = {
        "_id": GROUP,
        "owner_id": B,
        "member_ids": [A, B, C],
    }
    bill = prepare_expense(GROUP, A, DATA)
    bill["_id"] = BILL
    db.expenses.find_one.return_value = bill
    db.expenses.update_one.return_value.matched_count = 1
    db.expenses.delete_one.return_value.deleted_count = 1
    db.expenses.find.return_value.sort.return_value = [bill]
    db.expenses.insert_one.return_value.inserted_id = BILL
    identity = Mock(return_value=A)
    app.register_blueprint(
        create_expense_blueprint(identity, lambda *_: nullcontext(db.expenses))
    )
    return app.test_client(), db, identity


def test_authenticated_in_production():
    """Real expense routes always require a valid session."""
    app = create_app()
    assert "expenses" in app.blueprints
    assert app.test_client().get(LIST).status_code == 401
    app.extensions["mongo"].client.close()


@pytest.mark.parametrize(
    "method,path", [("get", LIST), ("post", LIST), ("patch", ITEM), ("delete", ITEM)]
)
@pytest.mark.parametrize(
    "status,code", [(401, "invalid_session"), (503, "account_unavailable")]
)
def test_session_failure(context, method, path, status, code):
    """Respect the validator's errors before any group or expense lookup."""
    client, db, identity = context

    def failure():
        abort(make_response({"error": code}, status))

    identity.side_effect = failure
    response = getattr(client, method)(path)
    assert response.status_code == status and response.json == {"error": code}
    identity.assert_called_once_with()
    assert not db.mock_calls


def test_create_and_list(context):
    """Derive the creator from the session even if the payer differs."""
    client, db, identity = context
    identity.return_value = B
    response = client.post(LIST, json=DATA)
    assert response.status_code == 201
    assert response.json["creator_id"] == str(B)
    assert response.json["payer_id"] == str(A)
    assert response.json["allocations"] == DINNER["expense"]["allocations"]
    db.groups.find_one.assert_called_with({"_id": GROUP}, session=None)
    assert db.expenses.insert_one.call_args.args[0]["creator_id"] == B
    db.groups.find_one.return_value["member_ids"].remove(C)
    history = client.get(LIST)
    assert history.status_code == 200
    assert history.json[0]["allocations"] == DINNER["expense"]["allocations"]
    db.expenses.find.assert_called_once_with(
        {"group_id": GROUP, "deleted": {"$ne": True}}, session="snapshot"
    )


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("post", LIST, DATA),
        ("get", LIST, None),
        ("patch", ITEM, EDIT),
        ("delete", ITEM, DELETE),
    ],
)
def test_former_creator(context, method, path, body):
    """A valid session does not restore a former member's access."""
    client, db, _ = context
    db.groups.find_one.return_value["member_ids"].remove(A)
    response = getattr(client, method)(path, json=body)
    assert response.status_code == 403
    db.expenses.find.assert_not_called()
    db.expenses.insert_one.assert_not_called()
    db.expenses.update_one.assert_not_called()
    db.expenses.delete_one.assert_not_called()


@pytest.mark.parametrize("removed,status", [(True, 403), (False, 200)])
def test_membership_during_cursor_iteration(context, removed, status):
    """Check membership after the cursor has been fully read."""
    client, db, _ = context
    members = [A, B, C]
    db.groups.find_one.side_effect = lambda *_, **kw: {"member_ids": members.copy()}
    original = db.expenses.find_one.return_value

    def rows():
        # MongoDB cursors fetch rows only when they are read.
        if removed:
            members.remove(A)
        yield original

    db.expenses.find.return_value.sort.return_value = rows()
    response = client.get(LIST)
    assert response.status_code == status
    if removed:
        assert response.json == {"error": "forbidden"}
    else:
        assert [row["id"] for row in response.json] == [str(BILL)]


@pytest.mark.parametrize("method,body", [("patch", EDIT), ("delete", DELETE)])
def test_group_owner_cannot_modify_others_bills(context, method, body):
    """Group ownership is distinct from authorship."""
    client, db, identity = context
    identity.return_value = B
    assert getattr(client, method)(ITEM, json=body).status_code == 403
    db.expenses.update_one.assert_not_called()
    db.expenses.delete_one.assert_not_called()


@pytest.mark.parametrize("former_payer", [True, False])
def test_read_only_history(context, former_payer):
    """Changing the parties in the request cannot unlock the saved bill."""
    client, db, _ = context
    db.groups.find_one.return_value["member_ids"].remove(C)
    if former_payer:
        bill = db.expenses.find_one.return_value
        bill.update(
            prepare_expense(
                GROUP, A, dict(DATA, payer_id=str(C), participant_ids=[str(A), str(B)])
            )
        )
    for changes in [
        {"description": "new"},
        {"payer_id": str(A), "participant_ids": [str(A)]},
    ]:
        response = client.patch(ITEM, json=dict(changes, expected_version=1))
        assert (
            response.status_code == 403
            and response.json["error"] == "expense_read_only"
        )
    assert client.delete(ITEM, json=DELETE).status_code == 403
    db.expenses.update_one.assert_not_called()
    db.expenses.delete_one.assert_not_called()


@pytest.mark.parametrize(
    "changes",
    [
        {"payer_id": str(BILL)},
        {"participant_ids": [str(BILL)]},
        {"participant_ids": None},
        {"creator_id": str(B)},
        {"amount_cents": 0},
    ],
)
def test_invalid_inputs(context, changes):
    """Reject outsiders, forged ownership and malformed fields before writing."""
    client, db, _ = context
    assert client.post(LIST, json={**DATA, **changes}).status_code == 400
    assert client.patch(ITEM, json={**EDIT, **changes}).status_code == 400
    db.expenses.insert_one.assert_not_called()
    db.expenses.update_one.assert_not_called()


def test_update_delete_and_conflicts(context):
    """Preserve the store's version checks and error codes over HTTP."""
    client, db, _ = context
    edited = client.patch(ITEM, json=EDIT)
    assert edited.status_code == 200 and edited.json["version"] == 2
    assert [row["amount_cents"] for row in edited.json["allocations"]] == [
        367,
        367,
        366,
    ]
    db.expenses.update_one.return_value.matched_count = 0
    assert client.patch(ITEM, json=EDIT).status_code == 409
    assert client.delete(ITEM, json={"expected_version": 2}).status_code == 409
    assert client.delete(ITEM, json={}).status_code == 400
    assert client.delete(ITEM, json=EDIT).status_code == 400
    response = client.delete(ITEM, json=DELETE)
    assert response.status_code == 204 and not response.data


def test_errors(context):
    """Handle bad JSON, invalid IDs, missing records and outages explicitly."""
    client, db, _ = context
    assert (
        client.post(LIST, data="[", content_type="application/json").status_code == 400
    )
    assert client.get("/api/groups/invalid/expenses").status_code == 400
    db.expenses.update_one.side_effect = NetworkTimeout("internal")
    failure = client.patch(ITEM, json=EDIT)
    assert failure.status_code == 503 and failure.json == {
        "error": "expense_reload_required"
    }
    db.expenses.update_one.assert_called_once()
    db.expenses.find_one.return_value = None
    assert client.delete(ITEM, json=DELETE).status_code == 404
    db.groups.find_one.return_value = None
    assert client.get(LIST).status_code == 404
    db.groups.find_one.side_effect = PyMongoError("internal")
    failure = client.get(LIST)
    assert failure.status_code == 503 and failure.json == {
        "error": "service_unavailable"
    }


@pytest.mark.parametrize("key", ["", "a" * 31, "g" * 32, "a" * 33])
def test_invalid_submission_key(context, key):
    """Do not silently treat a malformed header as an unkeyed request."""
    client, db, _ = context
    reply = client.post(LIST, json=DATA, headers={"Idempotency-Key": key})
    assert reply.status_code == 400 and reply.json == {
        "error": "invalid_submission_key"
    }
    db.expenses.insert_one.assert_not_called()


def test_keyed_creation(context):
    """The unique index scopes keys to the authenticated creator and group."""
    client, db, _ = context
    headers = {"Idempotency-Key": "a" * 32}
    response = client.post(LIST, json=DATA, headers=headers)
    assert response.status_code == 201 and "submission_key" not in response.json
    collection = db.expenses
    collection.create_index.assert_called_once_with(
        [("group_id", 1), ("creator_id", 1), ("submission_key", 1)],
        unique=True,
        partialFilterExpression={"submission_key": {"$exists": True}},
    )
    doc = collection.insert_one.call_args.args[0]
    assert doc["submission_key"] == "a" * 32
    assert doc["creator_id"] == A and doc["group_id"] == GROUP
    collection.insert_one.side_effect = DuplicateKeyError(
        "duplicate",
        11000,
        {"keyPattern": {"group_id": 1, "creator_id": 1, "submission_key": 1}},
    )
    conflict = client.post(LIST, json=dict(DATA, amount_cents=2000), headers=headers)
    assert conflict.status_code == 409 and conflict.json == {
        "error": "submission_key_reused"
    }
    assert collection.insert_one.call_count == 2
    collection.update_one.assert_not_called()


def test_missing_index_protection(context):
    """Never fall back to an unprotected insert when MongoDB is unavailable."""
    client, db, _ = context
    db.expenses.create_index.side_effect = NetworkTimeout("index unavailable")
    response = client.post(LIST, json=DATA, headers={"Idempotency-Key": "b" * 32})
    assert response.status_code == 503
    db.expenses.insert_one.assert_not_called()


def test_deleted_bill_is_absent(context):
    """A repeated Undo or edit must never dereference removed expense fields."""
    client, db, _ = context
    db.expenses.find_one.return_value = {
        "_id": BILL,
        "group_id": GROUP,
        "creator_id": A,
        "submission_key": "a" * 32,
        "deleted": True,
    }
    for response in (client.delete(ITEM, json=DELETE), client.patch(ITEM, json=EDIT)):
        assert response.status_code == 404 and response.json == {
            "error": "expense_not_found"
        }
    db.expenses.replace_one.assert_not_called()
    db.expenses.delete_one.assert_not_called()
    db.expenses.update_one.assert_not_called()
