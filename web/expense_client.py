"""Expense HTTP requests using the session supplied by the account adapter."""

import re

import requests
from flask import current_app


class ExpenseError(Exception):
    """An API refusal or a request whose outcome needs verification."""

    def __init__(self, status, code):
        super().__init__(code)
        self.status = status


def _saved_bill(body):
    """Undo needs the server-issued ID and a positive revision."""
    if (
        not isinstance(body, dict)
        or not isinstance(body.get("id"), str)
        or not body["id"]
    ):
        return False
    version = body.get("version")
    return isinstance(version, int) and not isinstance(version, bool) and version > 0


def _request(method, resource_id, token, data=None, key=None):
    if not re.fullmatch("[a-f0-9]{24}", resource_id):
        raise ExpenseError(404, "invalid_id")
    path = (
        f"groups/{resource_id}/expenses"
        if method in ("GET", "POST")
        else f"expenses/{resource_id}"
    )
    url = f"{current_app.config['API_URL']}/api/{path}"
    headers = {"Authorization": f"Bearer {token}"}
    if method == "POST":
        headers["Idempotency-Key"] = key
    status = 503
    try:
        response = requests.request(
            method,
            url,
            headers=headers,
            json=data,
            timeout=3,
            allow_redirects=False,
        )
        status = response.status_code
        if method == "DELETE" and status == 204:
            return None
        body = response.json()
    except requests.RequestException:
        body = None
    if isinstance(body, dict) and status in (400, 401, 403, 404, 409):
        raise ExpenseError(status, body.get("error", "invalid_response"))
    if method == "DELETE":
        raise ExpenseError(503, "expense_reload_required")
    if method != "GET":
        expected = 201 if method == "POST" else 200
        if status == expected and _saved_bill(body):
            return body
        raise ExpenseError(503, "expense_reload_required")
    if isinstance(body, list) and status == 200:
        return body
    raise ExpenseError(503, "service_unavailable")


def list_expenses(group_id, token):
    """Return saved allocations in API order."""
    return _request("GET", group_id, token)


def create_expense(group_id, token, data, key):
    """Submit once, even if the outcome is unknown."""
    return _request("POST", group_id, token, data, key)


def edit_expense(expense_id, token, data, version):
    """Send the version from the displayed bill, never a refreshed version."""
    return _request("PATCH", expense_id, token, {**data, "expected_version": version})


def undo_expense(expense_id, token, version):
    """Undo only the newly created version. Do not retry an uncertain delete."""
    _request("DELETE", expense_id, token, {"expected_version": version})
