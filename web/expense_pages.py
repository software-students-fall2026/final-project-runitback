"""Group expense pages registered only with a trusted group/session provider."""

from flask import Blueprint, render_template

from web.expense_client import ExpenseError, list_expenses


def dollars(cents):
    """Display integer cents without a float conversion."""
    return f"${cents // 100:,}.{cents % 100:02d}"


def create_expense_pages(require_group):
    """The adapter supplies the actor, session, group and member names."""
    pages = Blueprint("expense_pages", __name__)
    pages.add_app_template_filter(dollars, "dollars")

    @pages.get("/groups/<group_id>/expenses")
    def history(group_id):
        group = require_group(group_id)
        try:
            expenses = list_expenses(group_id, group["session_id"])
        except ExpenseError as error:
            return (
                render_template("expenses.html", group=group, expenses=None),
                error.status,
            )
        return render_template("expenses.html", group=group, expenses=expenses)

    return pages
