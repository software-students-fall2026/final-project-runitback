"""Use the RunItBack account API for the web host's AccountService."""

import re

from flask import g, has_request_context, request
import requests

from web.api_origin import api_origin
from web.auth import AccountUnavailable


def _valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{24}", value)


def _valid_token(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", value)


class AccountClient:
    """Exchange credentials once and let the API manage session lifetime."""

    def __init__(self, api_url):
        self._origin = api_origin(api_url)
        if not self._origin:
            raise AccountUnavailable

    def _request(self, method, path, *, data=None, token=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            with requests.Session() as http:
                http.trust_env = False
                response = http.request(
                    method,
                    self._origin + path,
                    json=data,
                    headers=headers,
                    timeout=3,
                    allow_redirects=False,
                )
                if response.status_code == 204:
                    return 204, {}
                body = response.json()
        except (requests.RequestException, ValueError):
            raise AccountUnavailable from None
        if not isinstance(body, dict):
            raise AccountUnavailable
        return response.status_code, body

    def ready(self) -> bool:
        """Ask the API for current dependency readiness."""
        status, body = self._request("GET", "/api/ready")
        if status == 503 and body.get("ready") is False:
            return False
        if status != 200 or body.get("ready") is not True:
            raise AccountUnavailable
        return True

    def _exchange(self, action, username, password):
        if not has_request_context():
            raise AccountUnavailable
        g.pop("account_exchange", None)
        status, body = self._request(
            "POST",
            f"/api/auth/{action}",
            data={"username": username, "password": password},
        )
        if action == "register":
            success, refusal, code = 201, 409, "username_taken"
        else:
            success, refusal, code = 200, 401, "invalid_credentials"
        if status == refusal and body.get("error") == code:
            return None
        user_id, token = body.get("user_id"), body.get("session_id")
        if status != success or not _valid_id(user_id) or not _valid_token(token):
            raise AccountUnavailable

        # An enclosing Flask app context can share g across multiple requests.
        marker = object()
        request.environ["runitback.exchange"] = marker
        g.account_exchange = (self, marker, user_id, token)
        return user_id

    def register(self, username: str, password: str) -> str | None:
        """Return the new user ID or None for a duplicate username."""
        return self._exchange("register", username, password)

    def authenticate(self, username: str, password: str) -> str | None:
        """Return the authenticated user ID or None for invalid credentials."""
        return self._exchange("login", username, password)

    def issue_session(self, user_id: str) -> str:
        """Consume only the current request's successful exchange."""
        if not has_request_context():
            raise AccountUnavailable
        exchange = g.pop("account_exchange", None)
        marker = request.environ.pop("runitback.exchange", None)
        if not exchange or exchange[:3] != (self, marker, user_id):
            raise AccountUnavailable
        return exchange[3]

    def valid_session(self, user_id: str, token: str) -> bool:
        """Check the current owner of a non-expired session with the API."""
        if not _valid_id(user_id) or not _valid_token(token):
            return False
        status, body = self._request("GET", "/api/auth/session", token=token)
        if status == 401 and body.get("error") == "invalid_session":
            return False
        if status != 200 or not _valid_id(body.get("user_id")):
            raise AccountUnavailable
        return body["user_id"] == user_id

    def revoke_session(self, token: str) -> None:
        """Require an acknowledged logout, including for a previously revoked token."""
        if not _valid_token(token):
            raise AccountUnavailable
        status, _ = self._request("POST", "/api/auth/logout", token=token)
        if status != 204:
            raise AccountUnavailable
