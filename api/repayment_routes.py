"""Protected balance and repayment routes. Only tests register this blueprint."""

from bson import ObjectId
from flask import Blueprint, abort, make_response, request
from pymongo.errors import PyMongoError

from api.repayments import Repayments
from api.splits import is_user_id


def _path_id(value):
    """Normalize hexadecimal path IDs before passing them to the store."""
    value = value.lower()
    if not is_user_id(value):
        abort(404)
    return value


def create_repayment_blueprint(require_session, require_member, store):
    """Inject server authorization and a versioned store with group_id_for(id)."""
    routes = Blueprint("repayments", __name__, url_prefix="/api")

    @routes.after_request
    def protect_response(response):
        # Validators may abort with their own response or a plain HTTP status.
        errors = {
            401: "invalid_session",
            403: "forbidden",
            404: "not_found",
            503: "unavailable",
        }
        status = response.status_code
        if status in errors:
            response = make_response({"error": errors[status]}, status)
        response.cache_control.no_store = True
        return response

    @routes.errorhandler(PyMongoError)
    @routes.errorhandler(OSError)
    def unavailable(_error):
        return {"error": "unavailable"}, 503

    def session_actor():
        actor = require_session()
        if not isinstance(actor, ObjectId):
            abort(401)
        return actor

    def for_member(group_id, actor):
        if require_member(ObjectId(group_id), actor) is not True:
            abort(403)
        # The service rechecks snapshot membership on each conditional attempt.
        return Repayments(store, group_id, str(actor))

    @routes.get("/groups/<group_id>/balances")
    def balances(group_id):
        actor = session_actor()
        return for_member(_path_id(group_id), actor).balances()

    @routes.route("/groups/<group_id>/repayments", methods=["GET", "POST"])
    def group_repayments(group_id):
        actor = session_actor()
        service = for_member(_path_id(group_id), actor)
        if request.method != "POST":
            return service.history()
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return {"error": "invalid_amount"}, 400
        return service.create(data, request.headers.get("Idempotency-Key"))

    @routes.post("/repayments/<payment_id>/confirm")
    def confirm(payment_id):
        actor = session_actor()
        payment_id = _path_id(payment_id)
        group_id = store.group_id_for(payment_id)
        if group_id is None:
            abort(404)
        if not is_user_id(group_id):
            abort(503)
        return for_member(group_id, actor).confirm(payment_id)

    return routes
