"""Protected balances route for a host with account and group adapters."""

from flask import Blueprint, abort, session

from web.balance_client import create_balance_client, valid_id
from web.balance_page import balance_page


def _check_group(group_id, group):
    """Reject a stale or unrelated context before making any balance request."""
    actor = session.get("user_id")
    token = session.get("session_id")
    if not valid_id(actor) or not isinstance(token, str) or not token:
        abort(401)
    if (
        not isinstance(group, dict)
        or group.get("id") != group_id
        or group.get("user_id") != actor
        or group.get("session_id") != token
    ):
        abort(403)
    members = group.get("member_ids")
    if not isinstance(members, list) or actor not in members:
        abort(403)
    names = group.get("names")
    if (
        not valid_id(group.get("owner_id"))
        or not all(map(valid_id, members))
        or not isinstance(group.get("name"), str)
        or not isinstance(names, dict)
        or not all(isinstance(names.get(uid), str) for uid in members)
    ):
        abort(503)


def create_balance_pages(require_group, login_required):
    """Require the host's membership loader and CSRF-protected login decorator."""
    if not callable(require_group) or not callable(login_required):
        raise TypeError("Balances require a group loader and login decorator.")
    pages = Blueprint("balance_pages", __name__)

    @pages.after_request
    def prevent_caching(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @pages.route("/groups/<group_id>/balances", methods=["GET", "POST"])
    @login_required
    def balances(group_id):
        if not valid_id(group_id):
            abort(404)
        group = require_group(group_id)
        _check_group(group_id, group)
        api = create_balance_client(session["session_id"], group_id)
        return balance_page(group, api)

    return pages
