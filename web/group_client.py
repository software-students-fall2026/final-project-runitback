"""Group HTTP requests using the session supplied by the account adapter."""

import requests
from flask import current_app

from web.balance_client import valid_id


class GroupError(Exception):
    """An API refusal or a request whose outcome is unknown."""

    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def _request(method, path, token, expected, data=None):
    try:
        with requests.Session() as client:
            client.trust_env = False
            reply = client.request(
                method,
                f"{current_app.config['API_URL']}/api/groups{path}",
                headers={"Authorization": f"Bearer {token}"},
                json=data,
                timeout=3,
                allow_redirects=False,
            )
            body = None if reply.status_code == 204 else reply.json()
    except requests.RequestException as error:
        raise GroupError(503, "service_unavailable") from error
    if reply.status_code == expected:
        return body
    if reply.status_code in (400, 401, 403, 404, 409) and isinstance(body, dict):
        raise GroupError(reply.status_code, body.get("error", "invalid_response"))
    raise GroupError(503, "service_unavailable")


def _listable(group):
    """The page links by ID, so never build links from a malformed reply."""
    return (
        isinstance(group, dict)
        and valid_id(group.get("id"))
        and all(isinstance(group.get(key), str) for key in ("name", "invite_code"))
        and isinstance(group.get("members"), list)
        and all(
            isinstance(member, dict) and valid_id(member.get("id"))
            for member in group["members"]
        )
    )


def list_groups(token):
    """Return the signed-in member's groups, newest first."""
    groups = _request("GET", "", token, 200)
    if not isinstance(groups, list) or not all(map(_listable, groups)):
        raise GroupError(503, "invalid_response")
    return groups


def create_group(token, name):
    """Create a group owned by the signed-in member."""
    return _request("POST", "", token, 201, {"name": name})


def rename_group(token, group_id, name):
    """Rename a group that the signed-in member belongs to."""
    return _request("PATCH", f"/{group_id}", token, 200, {"name": name})


def remove_member(token, group_id, user_id):
    """Remove someone as the owner, or leave when the ID is the caller's own."""
    _request("DELETE", f"/{group_id}/members/{user_id}", token, 204)


def delete_group(token, group_id):
    """Delete a settled group and its history as the owner."""
    _request("DELETE", f"/{group_id}", token, 204)


def join_group(token, code):
    """Join the group that issued this invite code."""
    return _request("POST", "/join", token, 200, {"invite_code": code})
