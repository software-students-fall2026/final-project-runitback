"""HTTP adapter for one authenticated group's balance and repayment requests."""

import re
from uuid import UUID

import requests
from flask import current_app

from web.api_origin import api_origin


def valid_id(value):
    """Only opaque API IDs may occupy a path segment."""
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{24}", value) is not None


def _valid_create(data, headers):
    if not isinstance(headers, dict) or set(headers) != {"Idempotency-Key"}:
        return False
    key = headers["Idempotency-Key"]
    try:
        if not isinstance(key, str) or str(UUID(key)) != key:
            return False
    except ValueError:
        return False
    if not isinstance(data, dict) or set(data) != {
        "payer_id",
        "recipient_id",
        "amount_cents",
    }:
        return False
    cents = data["amount_cents"]
    return (
        valid_id(data["payer_id"])
        and valid_id(data["recipient_id"])
        and isinstance(cents, int)
        and not isinstance(cents, bool)
        and cents > 0
    )


def _allowed(method, path, base, data, headers):
    if method == "POST" and path == base + "/repayments":
        return _valid_create(data, headers)
    if data is not None or headers is not None:
        return False
    if method == "GET":
        return path in (base + "/balances", base + "/repayments")
    return method == "POST" and re.fullmatch(
        r"/api/repayments/[0-9a-f]{24}/confirm", path
    )


def create_balance_client(session_id, group_id):
    """Bind a server-side bearer and group to the page's (status, JSON) adapter."""
    origin = api_origin(current_app.config.get("API_URL"))
    base = f"/api/groups/{group_id}"

    def call(method, path, *, json=None, headers=None):
        if (
            not origin
            or not valid_id(group_id)
            or not isinstance(session_id, str)
            or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", session_id)
            or not _allowed(method, path, base, json, headers)
        ):
            return 503, None
        outgoing = {"Authorization": f"Bearer {session_id}"}
        if headers:
            outgoing["Idempotency-Key"] = headers["Idempotency-Key"]
        try:
            response = requests.request(
                method,
                origin + path,
                headers=outgoing,
                json=json,
                timeout=3,
                allow_redirects=False,
            )
            body = response.json()
        except (requests.RequestException, ValueError):
            return 503, None
        if response.status_code == 201 and json is None:
            return 503, None
        return response.status_code, body

    return call
