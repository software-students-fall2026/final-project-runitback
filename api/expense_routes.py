"""Expense HTTP handlers. Registration requires the shared session validator."""

from bson import ObjectId
from flask import Blueprint, abort, current_app, make_response, request
from pymongo.errors import PyMongoError

from api import expense_store as store
from api.expenses import serialize_expense


def _reject(code, status):
    abort(make_response({"error": code}, status))


def _resource_id(value):
    if not ObjectId.is_valid(value):
        _reject("invalid_id", 400)
    return ObjectId(value)


def _members(database, group_id, actor, *, session=None):
    group = database.groups.find_one({"_id": group_id}, session=session)
    if group is None:
        _reject("group_not_found", 404)
    members = set(group["member_ids"])
    if actor not in members:
        _reject("forbidden", 403)
    return members


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        _reject("invalid_expense_fields", 400)
    return data.copy()


def _check_people(data, members):
    """For a patch, the unchanged references were checked on the saved bill."""
    participants = data.get("participant_ids", [])
    if not isinstance(participants, list):
        _reject("invalid_participants", 400)
    ids = participants + ([data["payer_id"]] if "payer_id" in data else [])
    for uid in ids:
        if not ObjectId.is_valid(uid) or ObjectId(uid) not in members:
            _reject("invalid_expense_member", 400)


def create_expense_blueprint(require_session, transaction):
    """The validator returns an authenticated ObjectId or ends the request."""
    routes = Blueprint("expenses", __name__, url_prefix="/api")

    @routes.errorhandler(PyMongoError)
    @routes.errorhandler(OSError)
    def unavailable(_error):
        return {"error": "service_unavailable"}, 503

    @routes.route("/groups/<group_id>/expenses", methods=["GET", "POST"])
    def group_expenses(group_id):
        actor = require_session()
        database = current_app.extensions["mongo"]
        group_id = _resource_id(group_id)
        if request.method != "POST":
            with database.client.start_session(snapshot=True) as session:
                _members(database, group_id, actor, session=session)
                rows = list(
                    store.list_expenses(database.expenses, group_id, session=session)
                )
            # Recheck current membership outside the snapshot after reading the cursor.
            _members(database, group_id, actor)
            return [serialize_expense(row) for row in rows]

        members = _members(database, group_id, actor)
        data = _body()
        _check_people(data, members)
        try:
            with transaction(database, group_id, members) as collection:
                doc = store.create_expense(
                    collection,
                    group_id,
                    actor,
                    data,
                    request.headers.get("Idempotency-Key"),
                )
        except ValueError as error:
            return {"error": str(error)}, 400
        return serialize_expense(doc), 201

    @routes.route("/expenses/<expense_id>", methods=["PATCH", "DELETE"])
    def change_expense(expense_id):
        actor = require_session()
        database = current_app.extensions["mongo"]
        current = database.expenses.find_one({"_id": _resource_id(expense_id)})
        if current is None or current.get("deleted") is True:
            _reject("expense_not_found", 404)
        members = _members(database, current["group_id"], actor)
        if actor != current["creator_id"]:
            _reject("forbidden", 403)
        # Check the saved parties first so a patch cannot remove the restriction.
        if current["payer_id"] not in members or not members.issuperset(
            current["participant_ids"]
        ):
            _reject("expense_read_only", 403)

        changes = _body()
        version = changes.pop("expected_version", None)
        if request.method == "DELETE":
            if changes:
                _reject("invalid_expense_fields", 400)
            with transaction(database, current["group_id"], members) as collection:
                store.delete_expense(collection, current, actor, version)
            return "", 204

        _check_people(changes, members)
        try:
            with transaction(database, current["group_id"], members) as collection:
                edited = store.edit_expense(
                    collection, current, actor, version, changes
                )
        except ValueError as error:
            return {"error": str(error)}, 400
        return serialize_expense(edited)

    return routes
