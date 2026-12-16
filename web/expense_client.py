"""Expense HTTP requests using the session supplied by the account adapter."""

import re

import requests
from flask import current_app


class ExpenseError(Exception):
    """An API refusal or a request whose outcome needs verification."""

    def __init__(self, status, code):
        super().__init__(code)
        self.status = status


def _request(group_id, token, data=None, key=None):
    if not re.fullmatch("[a-f0-9]{24}", group_id):
        raise ExpenseError(404, "invalid_group")
    url = f"{current_app.config['API_URL']}/api/groups/{group_id}/expenses"
    headers = {"Authorization": f"Bearer {token}"}
    writing = data is not None
    if writing:
        headers["Idempotency-Key"] = key
    status = 503
    try:
        response = requests.request(
            "POST" if writing else "GET",
            url,
            headers=headers,
            json=data,
            timeout=3,
            allow_redirects=False,
        )
        status = response.status_code
        body = response.json()
    except requests.RequestException:
        body = None
    if isinstance(body, dict) and status in (400, 401, 403, 404, 409):
        raise ExpenseError(status, body.get("error", "invalid_response"))
    if writing:
        if isinstance(body, dict) and status == 201 and body.get("id"):
            return body
        raise ExpenseError(503, "expense_reload_required")
    if isinstance(body, list) and status == 200:
        return body
    raise ExpenseError(503, "service_unavailable")


def list_expenses(group_id, token):
    """Return saved allocations in API order."""
    return _request(group_id, token)


def create_expense(group_id, token, data, key):
    """Submit once, even if the outcome is unknown."""
    return _request(group_id, token, data, key)
