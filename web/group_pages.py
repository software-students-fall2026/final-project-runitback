"""Group list and invitations that survive signing up or logging in."""

import re

from flask import Blueprint, redirect, render_template, request, session, url_for

from web.group_client import GroupError, create_group, join_group, list_groups

INVITE = re.compile(r"[A-Z0-9]{10}", re.ASCII)
UNAVAILABLE = "Groups are temporarily unavailable. Try again later."


def _remember(code):
    """Save a plausible code under the key that account switching preserves."""
    code = code.strip().upper()
    if not INVITE.fullmatch(code):
        return False
    session["pending_invite"] = code
    return True


def _groups(error=None, status=200):
    """Show the list, keeping any earlier error if the list also fails."""
    groups = []
    try:
        groups = list_groups(session["session_id"])
    except GroupError as failure:
        if failure.status == 401:
            return redirect("/login")
        error, status = error or UNAVAILABLE, failure.status
    name = request.form.get("name", "") if error else ""
    return render_template("groups.html", groups=groups, error=error, name=name), status


def _enter_code(error=None, status=200):
    return render_template("invite.html", code=None, error=error), status


def create_group_pages(login_required):
    """Require the account feature's CSRF-protected login decorator."""
    pages = Blueprint("group_pages", __name__)

    @pages.after_request
    def prevent_caching(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @pages.route("/groups", methods=["GET", "POST"])
    @login_required
    def index():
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
        return redirect(url_for(".index"), code=303)

    # Saving a code changes nothing on the server, so links can use GET.
    @pages.get("/invite")
    @pages.get("/invite/<code>")
    def invite(code=None):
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
        return redirect(url_for(".index"), code=303)

    return pages
