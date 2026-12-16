"""Dashboard tests with injected authentication and API clients."""

import requests

from web.app import create_app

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


def test_dashboard_renders_metrics_filters_and_chart_data():
    """The view receives identity and Insights only through injected adapters."""
    calls = []

    def client(group_id, token, month, year):
        calls.append((group_id, token, month, year))
        return INSIGHTS

    app = create_app(insights_client=client, token_provider=lambda: "session")
    response = app.test_client().get("/groups/dinner/insights?month=2026-12")

    assert response.status_code == 200
    assert calls == [("dinner", "session", "2026-12", None)]
    page = response.get_data(as_text=True)
    assert "Group spending" in page
    assert "$90.00" in page
    assert "Your share" in page
    assert "Paid by member" in page
    assert "2026-12" in page


def test_dashboard_fails_closed_without_account_integration():
    """The web app never creates a token when auth has not been integrated."""
    response = create_app().test_client().get("/groups/dinner/insights")

    assert response.status_code == 200
    assert b"Sign in through the account service" in response.data


def test_dashboard_rejects_combined_month_and_year_before_api_call():
    """The UI mirrors the API's mutually exclusive period contract."""
    app = create_app(
        insights_client=lambda *_: INSIGHTS, token_provider=lambda: "session"
    )
    response = app.test_client().get("/groups/dinner/insights?month=2026-12&year=2026")

    assert response.status_code == 400
    assert b"Choose either a month or a year" in response.data


def test_dashboard_reports_api_outage():
    """A failed API call renders an error state instead of stale mock data."""
    app = create_app(
        insights_client=lambda *_: (_ for _ in ()).throw(requests.ConnectionError()),
        token_provider=lambda: "session",
    )
    response = app.test_client().get("/groups/dinner/insights")

    assert response.status_code == 503
    assert b"Insights are temporarily unavailable" in response.data
