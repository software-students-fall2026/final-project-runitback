"""Dashboard tests with injected authentication and API clients."""

import re
from unittest.mock import Mock

import pytest
from werkzeug.exceptions import ServiceUnavailable

from web.app import create_app
from web.auth import AccountService

INSIGHTS = {
    "total_cents": 9000,
    "expense_count": 2,
    "group_spending_cents": 9000,
    "personal_share_cents": 3000,
    "amount_paid_cents": 6000,
    "largest_expense": {"description": "Pizza", "amount_cents": 6000},
    "spending_over_time": [{"period": "2026-12", "amount_cents": 9000}],
    "paid_by_member": [
        {"user_id": "alex", "amount_cents": 6000},
        {"user_id": "bea", "amount_cents": 3000},
    ],
}


GID = "4" * 24
URL = f"/groups/{GID}/insights"


@pytest.fixture(name="dashboard")
def dashboard_fixture(monkeypatch):
    """Use the actual login decorator and substitute only the remote services."""
    accounts = Mock(spec=AccountService)
    accounts.valid_session.return_value = True
    client = create_app(accounts, secret_key="insights-test").test_client()
    with client.session_transaction() as state:
        state.update(user_id="1" * 24, session_id="dummy")
    read = Mock(return_value=INSIGHTS)
    monkeypatch.setattr(
        "web.group_pages.require_group", lambda _: {"id": GID, "names": {}}
    )
    monkeypatch.setattr("web.group_pages._read", read)
    return client, read


def test_dashboard_renders_metrics_filters_and_chart_data(dashboard):
    """Pass a single period filter and render Linh's summary and charts."""
    client, read = dashboard
    response = client.get(URL + "?month=2026-12")
    assert response.status_code == 200
    read.assert_called_once_with(f"/{GID}/insights", {"month": "2026-12"})
    for label in (
        "Group spending",
        "$90.00",
        "Your share",
        "Paid by member",
        "2026-12",
    ):
        assert label in response.text


def test_dashboard_fails_closed_without_account_integration():
    """A signed-out visitor can only reach the sign-in screen."""
    response = create_app(secret_key="insights-test").test_client().get(URL)
    assert response.status_code == 302 and response.location == "/login"


@pytest.mark.parametrize("query", ["", "?month=2026-12", "?year=2026"])
def test_switching_period_sends_one_filter(dashboard, query):
    """Submitting either form leaves out the period applied before it."""
    page = dashboard[0].get(URL + query).text
    forms = re.findall(r"<form.*?</form>", page, re.S)
    assert [re.findall(r'name="(\w+)"', form) for form in forms] == [
        ["month"],
        ["year"],
    ]


def test_dashboard_rejects_combined_month_and_year_before_api_call(dashboard):
    """Month and year are mutually exclusive."""
    client, read = dashboard
    response = client.get(URL + "?month=2026-02&year=2026")
    assert (
        response.status_code == 400
        and "Choose either a month or a year" in response.text
    )
    read.assert_not_called()


def test_dashboard_reports_api_outage(dashboard):
    """An outage displays an error without stale totals."""
    client, read = dashboard
    read.side_effect = ServiceUnavailable
    response = client.get(URL)
    assert (
        response.status_code == 503
        and "Insights are temporarily unavailable" in response.text
    )


@pytest.fixture(name="http_dashboard")
def http_dashboard_fixture(monkeypatch):
    """Keep production adapters and mock only the remote HTTP responses."""
    uid = "1" * 24
    token = "x" * 43

    def reply(status, body):
        return Mock(status_code=status, json=Mock(return_value=body))

    def account_request(_self, method, url, **kwargs):
        assert method == "GET"
        assert url.endswith("/api/auth/session")
        assert kwargs["headers"]["Authorization"] == f"Bearer {token}"
        return reply(200, {"user_id": uid})

    remote = Mock(return_value=reply(200, INSIGHTS))

    def group_request(_self, url, **kwargs):
        assert kwargs["headers"]["Authorization"] == f"Bearer {token}"
        if url.endswith(f"/{GID}/insights"):
            return remote(url, **kwargs)
        assert url.endswith(f"/{GID}")
        return reply(
            200,
            {
                "id": GID,
                "name": "Dinner",
                "owner_id": uid,
                "member_ids": [uid],
                "names": {uid: "Alex"},
            },
        )

    monkeypatch.setattr("requests.Session.request", account_request)
    monkeypatch.setattr("requests.Session.get", group_request)

    client = create_app(secret_key="insights-test").test_client()
    with client.session_transaction() as state:
        state.update(user_id=uid, session_id=token)

    return client, remote


def test_production_dashboard_uses_authenticated_http_adapter(http_dashboard):
    """The default app forwards the authenticated session and period."""
    client, remote = http_dashboard
    response = client.get(URL + "?month=2026-12")
    assert response.status_code == 200
    assert "$90.00" in response.text
    assert remote.call_args.kwargs["params"] == {"month": "2026-12"}


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"total_cents": 9000, "expense_count": 2},
        dict(INSIGHTS, spending_over_time=[{}]),
        dict(INSIGHTS, personal_share_cents="invalid"),
    ],
)
def test_http_dashboard_rejects_invalid_responses(http_dashboard, body):
    """Malformed successful responses must not render a broken dashboard."""
    client, remote = http_dashboard
    remote.return_value.json.return_value = body
    response = client.get(URL)
    assert response.status_code == 503
    assert "Insights are temporarily unavailable" in response.text
    assert "$90.00" not in response.text


@pytest.mark.parametrize(
    "status, message",
    [
        (400, "Invalid period"),
        (401, "Your session expired"),
        (403, "You no longer have access"),
        (404, "This group could not be found"),
        (503, "Insights are temporarily unavailable"),
    ],
)
def test_http_dashboard_preserves_error_status(http_dashboard, status, message):
    """Display actionable errors without misclassifying API refusals."""
    client, remote = http_dashboard
    remote.return_value.status_code = status
    response = client.get(URL)
    assert response.status_code == status
    assert message in response.text
    assert "$90.00" not in response.text


def test_http_dashboard_preserves_currency_precision(http_dashboard):
    """All six monetary displays retain exact integer-cent precision."""
    client, remote = http_dashboard
    cents = 9007199254740993
    remote.return_value.json.return_value = {
        "total_cents": cents,
        "expense_count": 1,
        "group_spending_cents": cents,
        "personal_share_cents": cents,
        "amount_paid_cents": cents,
        "largest_expense": {
            "description": "Dinner",
            "amount_cents": cents,
        },
        "spending_over_time": [{"period": "2026-12", "amount_cents": cents}],
        "paid_by_member": [{"user_id": "1" * 24, "amount_cents": cents}],
    }
    response = client.get(URL)
    assert response.status_code == 200
    assert response.text.count("$90071992547409.93") == 6
    assert "$90071992547409.94" not in response.text
