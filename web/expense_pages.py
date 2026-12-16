"""Inline entry and history for an authenticated group."""

from datetime import date
import hashlib
import hmac
import secrets

from flask import Blueprint, current_app, redirect, render_template, request

from web.expense_client import ExpenseError, create_expense, list_expenses
from web.expense_form import amount_cents


def dollars(cents):
    """Display integer cents without a float conversion."""
    return f"${cents // 100:,}.{cents % 100:02d}"


def _signature(group, key):
    """Bind a submission to the session and the people shown on the form."""
    fields = [group["session_id"], group["id"], *sorted(group["member_ids"]), key]
    return hmac.new(
        current_app.secret_key.encode(), "|".join(fields).encode(), hashlib.sha256
    ).hexdigest()


def _submit(group, key):
    """Only the amount, description and local calendar date come from the form."""
    signature = request.form.get("signature", "")
    if not key or not hmac.compare_digest(
        signature.encode(), _signature(group, key).encode()
    ):
        raise ExpenseError(409, "changed_group")
    amount = amount_cents(request.form.get("amount", ""))
    description = request.form.get("description", "").strip()
    if not description:
        raise ValueError("Enter a description.")
    data = {
        "amount_cents": amount,
        "description": description,
        "expense_date": request.form.get("expense_date") or date.today().isoformat(),
        "payer_id": group["user_id"],
        "participant_ids": group["member_ids"],
        "split_type": "equal",
    }
    create_expense(group["id"], group["session_id"], data, key)


def create_expense_pages(require_group):
    """The adapter supplies the actor, session, group and member names."""
    pages = Blueprint("expense_pages", __name__)
    pages.add_app_template_filter(dollars, "dollars")

    @pages.route("/groups/<group_id>/expenses", methods=["GET", "POST"])
    def history(group_id):
        group = require_group(group_id)
        key = (
            request.form.get("key", "")
            if request.method == "POST"
            else secrets.token_hex(16)
        )
        message = None
        status = 200
        if request.method == "POST":
            try:
                _submit(group, key)
            except ValueError as error:
                status, message = 400, str(error)
            except ExpenseError as error:
                status = error.status
                if status == 400:
                    message = "Check the amount and description, then try again."
                elif str(error) == "changed_group":
                    message = "This form is out of date. Reload to check the group."
                else:
                    message = "Entry unconfirmed. Reload history before adding another."
            else:
                return redirect(request.path, code=303)
        try:
            expenses = list_expenses(group_id, group["session_id"])
        except ExpenseError as error:
            expenses = None
            status = error.status
        locked = status not in (200, 400) or expenses is None
        return (
            render_template(
                "expenses.html",
                group=group,
                expenses=expenses,
                key=key,
                signature="" if locked else _signature(group, key),
                message=message,
                locked=locked,
            ),
            status,
        )

    return pages
