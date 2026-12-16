"""Group list, invitations and the shared group context for feature pages."""

import re

import requests
from werkzeug.exceptions import HTTPException, ServiceUnavailable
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
from web.group_client import (
    GroupError,
    create_group,
    delete_group,
    join_group,
    list_groups,
    remove_member,
    rename_group,
)

pages = Blueprint("group_pages", __name__)
INVITE = re.compile(r"[A-Z0-9]{10}", re.ASCII)
BAD_NAME = "Use a name with 1–60 characters."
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


def _groups(error=None, status=200, name=""):
    """Show the list, keeping any earlier error if the list also fails."""
    rows = []
    try:
        rows = list_groups(session["session_id"])
    except GroupError as failure:
        if failure.status == 401:
            return redirect("/login")
        error, status = error or UNAVAILABLE, failure.status
    return render_template("groups.html", groups=rows, error=error, name=name), status


def _enter_code(error=None, status=200):
    return render_template("invite.html", code=None, error=error), status


@pages.route("/groups", methods=["GET", "POST"])
@login_required
def groups():
    """List the member's groups or create one."""
    if request.method != "POST":
        return _groups()
    name = request.form.get("name", "")
    try:
        create_group(session["session_id"], name)
    except GroupError as error:
        if error.status == 401:
            return redirect("/login")
        if error.status == 400:
            return _groups(BAD_NAME, 400, name)
        return _groups(
            "Couldn’t confirm the group was created. Check the list first.", 503, name
        )
    return redirect(url_for(".groups"), code=303)


@pages.post("/groups/<group_id>/name")
@login_required
def rename(group_id):
    """Rename a group, then show the list with the saved name."""
    if not valid_id(group_id):
        abort(404)
    try:
        rename_group(session["session_id"], group_id, request.form.get("name", ""))
    except GroupError as error:
        if error.status == 401:
            return redirect("/login")
        if error.status == 400:
            return _groups(BAD_NAME, 400)
        if error.status == 403:
            return _groups("You’re not in that group.", 403)
        return _groups("Couldn’t confirm the new name. Check the list first.", 503)
    return redirect(url_for(".groups"), code=303)


def _refusal(error, who):
    """Say what to do next. Balances can fix only the first two."""
    if error.code == "unsettled_balance":
        return f"{who} a $0 balance first. Settle up, then try again."
    if error.code == "pending_repayment":
        return (
            "A payment is waiting for the recipient to confirm it. "
            "Try again after that."
        )
    if error.code == "owner_cannot_leave":
        return "The owner can’t leave the group."
    if error.code == "group_conflict":
        return "The group just changed. Try again."
    return "Couldn’t confirm the change. Check your groups before trying again."


def _confirm(template, who, change, **context):
    """Show a confirmation page, and make the change only when it is submitted."""
    message, unsettled, status = None, False, 200
    if request.method == "POST":
        try:
            change()
            return redirect(url_for(".groups"), code=303)
        except GroupError as error:
            if error.status == 401:
                return redirect("/login")
            message, status = _refusal(error, who), error.status
            unsettled = error.code in ("unsettled_balance", "pending_repayment")
    page = render_template(template, error=message, unsettled=unsettled, **context)
    return page, status


@pages.route("/groups/<group_id>/members/<user_id>/remove", methods=["GET", "POST"])
@login_required
def remove(group_id, user_id):
    """Confirm before the owner removes someone or a member leaves."""
    group = require_group(group_id)
    leaving = user_id == session["user_id"]
    if user_id not in group["member_ids"]:
        return _groups("That person isn’t in the group.", 404)
    if not leaving and group["owner_id"] != session["user_id"]:
        abort(403)
    return _confirm(
        "depart.html",
        "You need" if leaving else "They need",
        lambda: remove_member(session["session_id"], group_id, user_id),
        group=group,
        user_id=user_id,
    )


@pages.route("/groups/<group_id>/delete", methods=["GET", "POST"])
@login_required
def delete(group_id):
    """Confirm before the owner deletes the group for everyone."""
    group = require_group(group_id)
    if group["owner_id"] != session["user_id"]:
        abort(403)
    return _confirm(
        "delete_group.html",
        "Everyone needs",
        lambda: delete_group(session["session_id"], group_id),
        group=group,
    )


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
    # Another tab may have saved a newer invite than the one this form showed.
    stale = request.method == "POST" and request.form.get("code") != code
    if stale or request.method != "POST":
        error = "You opened another invite. Check this code before joining."
        page = render_template("invite.html", code=code, error=error if stale else None)
        return page, 409 if stale else 200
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


def _valid_insights(summary):
    """Reject incompatible or malformed dashboard responses."""
    if not isinstance(summary, dict):
        return False

    fields = (
        "total_cents",
        "expense_count",
        "group_spending_cents",
        "personal_share_cents",
        "amount_paid_cents",
    )
    if not all(
        isinstance(summary.get(field), int)
        and not isinstance(summary[field], bool)
        and summary[field] >= 0
        for field in fields
    ):
        return False

    if "largest_expense" not in summary:
        return False
    largest = summary["largest_expense"]
    if largest is not None and not _valid_insight_row(largest, "description"):
        return False

    return all(
        isinstance(summary.get(series), list)
        and all(_valid_insight_row(row, label) for row in summary[series])
        for series, label in (
            ("spending_over_time", "period"),
            ("paid_by_member", "user_id"),
        )
    )


def _valid_insight_row(row, label):
    """Validate the fields required to render a metric or chart row."""
    return (
        isinstance(row, dict)
        and isinstance(row.get(label), str)
        and isinstance(row.get("amount_cents"), int)
        and not isinstance(row["amount_cents"], bool)
        and row["amount_cents"] >= 0
    )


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
            if not _valid_insights(summary):
                summary = None
                raise ServiceUnavailable
        except HTTPException as failure:
            messages = {
                400: "Invalid period. Choose a valid month or year.",
                401: "Your session expired. Please sign in again.",
                403: "You no longer have access to this group.",
                404: "This group could not be found.",
            }
            status = failure.code if failure.code in messages else 503
            error = messages.get(
                status,
                "Insights are temporarily unavailable. Try again shortly.",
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
