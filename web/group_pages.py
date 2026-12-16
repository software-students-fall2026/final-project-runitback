"""Authenticated group navigation and read-only API adapters."""

import requests
from werkzeug.exceptions import ServiceUnavailable
from flask import Blueprint, abort, current_app, render_template, request, session

from web.auth import login_required
from web.balance_client import valid_id

pages = Blueprint("group_pages", __name__)


def _read(path, params=None):
    try:
        with requests.Session() as client:
            client.trust_env = False
            reply = client.get(
                current_app.config["API_URL"] + "/api/groups" + path,
                headers={"Authorization": f"Bearer {session['session_id']}"},
                params=params,
                timeout=3,
                allow_redirects=False,
            )
            if reply.status_code in (400, 401, 403, 404):
                abort(reply.status_code)
            if reply.status_code != 200:
                abort(503)
            return reply.json()
    except (requests.RequestException, ValueError):
        abort(503)


def require_group(group_id):
    """Supply only the group belonging to the authenticated API request."""
    if not valid_id(group_id):
        abort(404)
    row = _read("/" + group_id)
    if not isinstance(row, dict) or row.get("id") != group_id:
        abort(503)
    if session["user_id"] not in row.get("member_ids", []):
        abort(403)
    if not all(
        isinstance(row.get("names", {}).get(uid), str) for uid in row["member_ids"]
    ):
        abort(503)
    return dict(row, user_id=session["user_id"], session_id=session["session_id"])


@pages.get("/groups")
@login_required
def groups():
    """List groups returned for this account only."""
    rows = _read("")
    if not isinstance(rows, list) or not all(
        isinstance(row, dict)
        and valid_id(row.get("id"))
        and isinstance(row.get("name"), str)
        for row in rows
    ):
        abort(503)
    return render_template("groups.html", groups=rows)


@pages.get("/groups/<group_id>/insights")
@login_required
def insights(group_id):
    """Use the same authenticated session for the group and the dashboard."""
    group = require_group(group_id)
    month, year = request.args.get("month"), request.args.get("year")
    error, summary, status = None, None, 200
    if month and year:
        error, status = "Choose either a month or a year.", 400
    else:
        filters = {k: v for k, v in (("month", month), ("year", year)) if v}
        try:
            summary = _read(f"/{group_id}/insights", filters)
        except ServiceUnavailable:
            error, status = (
                "Insights are temporarily unavailable. Try again shortly.",
                503,
            )
    return (
        render_template(
            "insights.html",
            group=group,
            insights=summary,
            error=error,
            month=month,
            year=year,
        ),
        status,
    )
