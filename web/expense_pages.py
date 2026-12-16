"""Inline entry and history for an authenticated group."""

from datetime import date
import hashlib
import hmac
import secrets

from flask import (
    Blueprint,
    current_app,
    redirect,
    render_template,
    request,
    url_for,
    abort,
    session,
)

from web.expense_client import (
    ExpenseError,
    create_expense,
    edit_expense,
    list_expenses,
    delete_expense,
)
from web.expense_form import expense_input, edit_input


def dollars(cents):
    """Display integer cents without a float conversion."""
    return f"${cents // 100:,}.{cents % 100:02d}"


def _signature(group, key, action="create"):
    """Bind a submission to the session and the people shown on the form."""
    fields = [
        group["session_id"],
        group["id"],
        *sorted(group["member_ids"]),
        action,
        key,
    ]
    return hmac.new(
        current_app.secret_key.encode(), "|".join(fields).encode(), hashlib.sha256
    ).hexdigest()


def _verify(group, key, action):
    """Check the group snapshot before accepting any optional changes."""
    signature = request.form.get("signature", "")
    if not key or not hmac.compare_digest(
        signature.encode(), _signature(group, key, action).encode()
    ):
        raise ExpenseError(409, "changed_group")


def _validation_message(error):
    if str(error) == "invalid_split_total":
        if request.form.get("split_type") == "percentage":
            return "Percentages must add up to 100%."
        return "Exact amounts must add up to the expense total."
    return "Check the expense details and try again."


def _can_edit(group, bill):
    people = [bill["payer_id"], *bill["participant_ids"]]
    return bill["creator_id"] == group["user_id"] and set(people).issubset(
        group["member_ids"]
    )


def _write_message(error):
    if error.status == 400:
        return _validation_message(error)
    if str(error) == "changed_group":
        return "This form is out of date. Reload to check the group."
    if str(error) == "pending_repayment":
        return "This change would invalidate a pending payment. Check balances first."
    if str(error) == "expense_conflict":
        return (
            "This expense changed since you opened it. Your changes weren’t saved. "
            "Reload before editing again."
        )
    if error.status in (403, 404):
        return "This expense is no longer available to change. Reload history."
    return "Couldn’t confirm the change. Reload history before trying again."


def _save(group, key, expense_id):
    action = f"edit:{expense_id}" if expense_id else "create"
    _verify(group, key, action)
    data = expense_input(request.form, group)
    if expense_id:
        edit_expense(expense_id, group["session_id"], data, int(key))
        return
    saved = create_expense(group["id"], group["session_id"], data, key)
    version = str(saved["version"])
    session["expense_undo"] = {
        "id": saved["id"],
        "version": version,
        "signature": _signature(group, version, "undo:" + saved["id"]),
    }


def _receipt(group, expenses):
    """Show Undo on the redirect only, using the original creation version."""
    receipt = session.pop("expense_undo", None)
    if receipt:
        for bill in expenses:
            if (
                bill["id"] == receipt["id"]
                and str(bill["version"]) == receipt["version"]
                and _can_edit(group, bill)
            ):
                return {
                    **receipt,
                    "description": bill["description"],
                    "amount": bill["amount_cents"],
                }
    return None


def _page(group, expense_id, key, message=None, status=200):
    """Render one form for both creation and edits, keeping failed input intact."""
    values = request.form
    try:
        expenses = list_expenses(group["id"], group["session_id"])
    except ExpenseError as error:
        expenses = None
        status = error.status
    if expense_id and request.method == "GET" and expenses is not None:
        bill = next((row for row in expenses if row["id"] == expense_id), None)
        if bill is None:
            abort(404)
        if not _can_edit(group, bill):
            abort(403)
        key = str(bill["version"])
        values = edit_input(bill)
    locked = status not in (200, 400) or expenses is None
    action = f"edit:{expense_id}" if expense_id else "create"
    return (
        render_template(
            "expenses.html",
            group=group,
            today=date.today().isoformat(),
            expenses=expenses,
            key=key,
            signature="" if locked else _signature(group, key, action),
            message=message,
            locked=locked,
            editing=expense_id,
            fields=values,
            can_edit=_can_edit,
            sign=_signature,
            receipt=(
                _receipt(group, expenses)
                if request.method == "GET" and not expense_id and expenses is not None
                else None
            ),
        ),
        status,
    )


def create_expense_pages(require_group):
    """The adapter supplies the actor, session, group and member names."""
    pages = Blueprint("expense_pages", __name__)
    pages.add_app_template_filter(dollars, "dollars")

    @pages.route("/groups/<group_id>/expenses", methods=["GET", "POST"])
    @pages.route(
        "/groups/<group_id>/expenses/<expense_id>/edit", methods=["GET", "POST"]
    )
    def history(group_id, expense_id=None):
        group = require_group(group_id)
        if request.method == "GET":
            return _page(group, expense_id, secrets.token_hex(16))
        key = request.form.get("expected_version" if expense_id else "key", "")
        try:
            _save(group, key, expense_id)
        except ValueError as error:
            return _page(group, expense_id, key, str(error), 400)
        except ExpenseError as error:
            return _page(group, expense_id, key, _write_message(error), error.status)
        return redirect(url_for(".history", group_id=group_id), code=303)

    @pages.post(
        "/groups/<group_id>/expenses/<expense_id>/undo", defaults={"action": "undo"}
    )
    @pages.post(
        "/groups/<group_id>/expenses/<expense_id>/delete", defaults={"action": "delete"}
    )
    def remove(group_id, expense_id, action):
        group = require_group(group_id)
        version = request.form.get("expected_version", "")
        try:
            _verify(group, version, f"{action}:{expense_id}")
            delete_expense(expense_id, group["session_id"], int(version))
        except ExpenseError as error:
            message = _write_message(error)
            if str(error) == "pending_repayment":
                message = _write_message(error)
            if str(error) == "expense_conflict":
                message = (
                    "This expense changed after it was added. Undo did not remove it."
                    if action == "undo"
                    else "This expense changed. It wasn’t deleted. Reload history to review it."
                )
            return _page(group, None, "", message, error.status)
        return redirect(url_for(".history", group_id=group_id), code=303)

    return pages
