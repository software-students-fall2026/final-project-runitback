"""Group list, invitations and the shared group context for feature pages."""

import re

import requests
from werkzeug.exceptions import ServiceUnavailable
from flask import (
    Blueprint,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from web.auth import login_required
from web.balance_client import valid_id
from web.group_client import GroupError, create_group, join_group, list_groups

pages = Blueprint("group_pages", __name__)
INVITE = re.compile(r"[A-Z0-9]{10}", re.ASCII)
UNAVAILABLE = "Groups are temporarily unavailable. Try again later."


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


def _remember(code):
    """Save a plausible code under the key that account switching preserves."""
    code = code.strip().upper()
    if not INVITE.fullmatch(code):
        return False
    session["pending_invite"] = code
    return True


def _groups(error=None, status=200):
    """Show the list, keeping any earlier error if the list also fails."""
    rows = []
    try:
        rows = list_groups(session["session_id"])
    except GroupError as failure:
        if failure.status == 401:
            return redirect("/login")
        error, status = error or UNAVAILABLE, failure.status
    name = request.form.get("name", "") if error else ""
    return render_template("groups.html", groups=rows, error=error, name=name), status


def _enter_code(error=None, status=200):
    return render_template("invite.html", code=None, error=error), status


@pages.route("/groups", methods=["GET", "POST"])
@login_required
def groups():
    """List the member's groups or create one."""
    if request.method != "POST":
        return _groups()
    try:
        create_group(session["session_id"], request.form.get("name", ""))
    except GroupError as error:
        if error.status == 401:
            return redirect("/login")
        if error.status == 400:
            return _groups("Use a name with 1–60 characters.", 400)
        return _groups(
            "Couldn’t confirm the group was created. Check the list first.", 503
        )
    return redirect(url_for(".groups"), code=303)


# Saving a code changes nothing on the server, so links can use GET.
@pages.get("/invite")
@pages.get("/invite/<code>")
def invite(code=None):
    """Keep an invite through signup or login."""
    code = request.args.get("code") if code is None else code
    if code is None:
        return _enter_code()
    if not _remember(code):
        return _enter_code("That invite isn’t valid. Check the code.", 400)
    return redirect(url_for(".resume") if session.get("user_id") else "/signup")


# Joining needs a confirmed POST, so opening a link never adds anyone.
@pages.route("/invite/resume", methods=["GET", "POST"])
@login_required
def resume():
    """Ask the signed-in user to confirm joining."""
    code = session.get("pending_invite")
    if not code:
        return redirect(url_for(".invite"))
    if request.method != "POST":
        return render_template("invite.html", code=code, error=None)
    try:
        join_group(session["session_id"], code)
    except GroupError as error:
        if error.status == 401:
            return redirect("/login")
        if error.status in (400, 404):
            session.pop("pending_invite")
            return _enter_code("No group uses that invite. Check the code.", 404)
        return render_template("invite.html", code=code, error=UNAVAILABLE), 503
    session.pop("pending_invite")
    return redirect(url_for(".groups"), code=303)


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
