"""Group HTTP requests using the session supplied by the account adapter."""

import requests
from flask import current_app


class GroupError(Exception):
    """An API refusal or a request whose outcome is unknown."""

    def __init__(self, status, code):
        super().__init__(code)
        self.status = status


def _request(method, path, token, expected, data=None):
    try:
        response = requests.request(
            method,
            f"{current_app.config['API_URL']}/api/groups{path}",
            headers={"Authorization": f"Bearer {token}"},
            json=data,
            timeout=3,
            allow_redirects=False,
        )
        body = response.json()
    except requests.RequestException as error:
        raise GroupError(503, "service_unavailable") from error
    if response.status_code == expected:
        return body
    if response.status_code in (400, 401, 404) and isinstance(body, dict):
        raise GroupError(response.status_code, body.get("error", "invalid_response"))
    raise GroupError(503, "service_unavailable")


def list_groups(token):
    """Return the signed-in member's groups, newest first."""
    return _request("GET", "", token, 200)


def create_group(token, name):
    """Create a group owned by the signed-in member."""
    return _request("POST", "", token, 201, {"name": name})


def join_group(token, code):
    """Join the group that issued this invite code."""
    return _request("POST", "/join", token, 200, {"invite_code": code})
