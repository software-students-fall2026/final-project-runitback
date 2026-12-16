"""Remove members or delete a group, once the people affected have settled up."""

from time import sleep

from bson import ObjectId
from flask import Blueprint, current_app
from pymongo.errors import PyMongoError

from api.groups import new_code
from api.repayment_store import MongoRepaymentStore, _transaction
from api.repayments import departure_status

WRITE_CONFLICT, DUPLICATE_KEY = 112, 11000


class Refused(Exception):
    """A change that the group's rules or a competing write rejected."""

    def __init__(self, code, status):
        super().__init__(code)
        self.status = status


def _depart(database, session, group_id, actor, target):
    """Check and change the group together, or raise to roll everything back."""
    group = database.groups.find_one(
        {"_id": group_id, "member_ids": actor}, session=session
    )
    leaving = actor == target
    if group is None or not (leaving or group["owner_id"] == actor):
        raise Refused("forbidden", 403)
    if target == group["owner_id"]:
        raise Refused("owner_cannot_leave", 409)
    if target not in group["member_ids"]:
        raise Refused("not_member", 404)
    ledger = MongoRepaymentStore(database).read_in_session(str(group_id), session)
    status = departure_status(ledger, target)
    if status.pending:
        raise Refused("pending_repayment", 409)
    if not status.can_leave:
        raise Refused("unsettled_balance", 409)
    # The new version makes bills and payments being saved recheck membership.
    changes = {"$pull": {"member_ids": target}, "$inc": {"ledger_version": 1}}
    if not leaving:
        # Otherwise the removed person could rejoin with the code they know.
        changes["$set"] = {"invite_code": new_code()}
    database.groups.update_one({"_id": group_id}, changes, session=session)


def _delete(database, session, group_id, actor):
    """Erase a settled group with its history, or raise to keep all of it."""
    group = database.groups.find_one(
        {"_id": group_id, "member_ids": actor}, session=session
    )
    if group is None or group["owner_id"] != actor:
        raise Refused("forbidden", 403)
    ledger = MongoRepaymentStore(database).read_in_session(str(group_id), session)
    if any(row["status"] == "pending" for row in ledger.repayments.values()):
        raise Refused("pending_repayment", 409)
    if any(row["balance_cents"] for row in ledger.balances()):
        raise Refused("unsettled_balance", 409)
    # Saving a bill or payment updates the group, so it conflicts with this.
    database.groups.delete_one({"_id": group_id}, session=session)
    for history in (database.expenses, database.repayments):
        history.delete_many({"group_id": group_id}, session=session)


def _may_retry(error):
    """Retry only when MongoDB definitely rolled the attempt back."""
    if error.has_error_label("UnknownTransactionCommitResult"):
        return False
    return error.has_error_label("TransientTransactionError") or getattr(
        error, "code", None
    ) in (WRITE_CONFLICT, DUPLICATE_KEY)


def _run(change, database, *details):
    """Recheck every rule on each attempt, because the group may have changed."""
    for delay in (0, 0.01, 0.03, 0.09, 0.18):
        sleep(delay)
        try:
            with _transaction(database) as session:
                change(database, session, *details)
            return
        except PyMongoError as error:
            if not _may_retry(error):
                raise
    raise Refused("group_conflict", 409)


def create_departure_blueprint(require_session):
    """The validator returns an authenticated ObjectId or ends the request."""
    routes = Blueprint("departures", __name__, url_prefix="/api/groups")

    @routes.errorhandler(Refused)
    def refused(error):
        return {"error": str(error)}, error.status

    @routes.errorhandler(PyMongoError)
    @routes.errorhandler(OSError)
    def unavailable(_error):
        return {"error": "service_unavailable"}, 503

    @routes.delete("/<group_id>/members/<user_id>")
    def remove(group_id, user_id):
        actor = require_session()
        if not (ObjectId.is_valid(group_id) and ObjectId.is_valid(user_id)):
            return {"error": "not_found"}, 404
        database = current_app.extensions["mongo"]
        _run(_depart, database, ObjectId(group_id), actor, ObjectId(user_id))
        return "", 204

    @routes.delete("/<group_id>")
    def delete(group_id):
        actor = require_session()
        if not ObjectId.is_valid(group_id):
            return {"error": "not_found"}, 404
        _run(_delete, current_app.extensions["mongo"], ObjectId(group_id), actor)
        return "", 204

    return routes
