"""Verify account-to-group navigation and expense access through the real factory."""

import re
from unittest.mock import Mock, patch

import pytest
from requests import Timeout

from web.app import create_app
from web.auth import AccountService

GID, USER = "4" * 24, "1" * 24
GROUP = {
    "id": GID,
    "name": "Dinner",
    "owner_id": USER,
    "member_ids": [USER],
    "names": {USER: "Theo"},
    "members": [{"id": USER, "username": "Theo"}],
    "invite_code": "ABCDEFGH23",
}


@pytest.fixture(name="signed_in")
def signed_in_fixture():
    """Use a valid server session with a strict account service double."""
    accounts = Mock(spec=AccountService)
    accounts.valid_session.return_value = True
    client = create_app(accounts, secret_key="group-test").test_client()
    with client.session_transaction() as state:
        state.update(user_id=USER, session_id="dummy", csrf_token="sample")
    return client


@patch("web.group_pages.requests.Session")
def test_navigation(http, signed_in):
    """Navigate from the account to all three pages without exposing identity data."""
    assert 'href="/groups"' in signed_in.get("/account").text
    get = http.return_value.__enter__.return_value.get
    get.return_value.status_code = 200
    with patch("web.group_pages.list_groups", return_value=[GROUP]):
        result = signed_in.get("/groups")
    assert result.status_code == 200 and result.cache_control.no_store
    assert f'href="/groups/{GID}/expenses"' in result.text
    assert result.text.index("data-group-id=") < result.text.index('class="new-group"')
    assert result.text.count('class="group-dialog"') == 1
    for suffix in ("balances", "expenses", "insights"):
        assert f'data-{suffix}-url="/groups/{GID}/{suffix}"' in result.text
    get.return_value.json.return_value = GROUP
    with patch("web.expense_pages.list_expenses", return_value=[]):
        page = signed_in.get(f"/groups/{GID}/expenses")
        assert get.call_args.kwargs["headers"] == {"Authorization": "Bearer dummy"}
        assert not get.call_args.kwargs["allow_redirects"]
        assert page.status_code == 200 and 'name="csrf_token"' in page.text
        assert 'id="group-switcher"' in page.text
        assert 'data-current-tab="expenses"' in page.text
        assert 'aria-label="View 1 member"' in page.text
        assert f'data-expense-balance-url="/groups/{GID}/balances"' in page.text
        assert "dummy" not in page.text
    get.reset_mock()
    assert signed_in.post(f"/groups/{GID}/expenses").status_code == 400
    get.assert_not_called()


@pytest.mark.parametrize("page", ["", "/expenses", "/balances", "/insights"])
@patch("web.group_pages.requests.Session")
def test_shared_header(http, signed_in, page):
    """Every group page has the same logo, name and links, even in an outage."""
    get = http.return_value.__enter__.return_value.get
    get.return_value.status_code = 200
    get.return_value.json.return_value = GROUP
    # The group loads, but Insights data after it does not.
    get.side_effect = [get.return_value, Timeout()]
    with patch("web.group_pages.list_groups", return_value=[GROUP]):
        text = signed_in.get(f"/groups/{GID}{page}" if page else "/groups").text
    headers = re.findall(r"<header.*?</header>", text, re.S)
    assert len(headers) == 1 and "site_header.css" in text
    assert "<svg" in headers[0] and "RunItBack" in headers[0]
    assert re.findall(r'href="([^"]+)"', headers[0]) == ["/groups", "/account"]


@patch("web.group_pages.requests.Session")
def test_failed_group_reads(http, signed_in):
    """A missing group, malformed response or outage cannot show a stale page."""
    get = http.return_value.__enter__.return_value.get
    get.return_value.status_code = 200
    for body, code in [
        (None, 503),
        (dict(GROUP, names={}), 503),
        (dict(GROUP, member_ids=[]), 403),
    ]:
        get.return_value.json.return_value = body
        assert signed_in.get(f"/groups/{GID}/balances").status_code == code
    assert signed_in.get("/groups/invalid/expenses").status_code == 404
    path = f"/groups/{GID}/balances"
    for status in (403, 503):
        get.return_value.status_code = status
        assert signed_in.get(path).status_code == status
    get.side_effect = Timeout()
    assert signed_in.get(path).status_code == 503
