"""HTTP tests for the Insights endpoint authorization boundary."""

from bson import ObjectId

from api.app import create_app
from api.tests.test_insights_calculations import insight_database


def insights_client():
    """Create an app using IDs compatible with the future Mongo collections."""
    actor = ObjectId("000000000000000000000001")
    group = ObjectId("000000000000000000000004")
    other_group = ObjectId("000000000000000000000007")
    app = create_app(lambda token: actor if token == "valid" else None)
    database = insight_database()
    database["groups"].documents = [
        {"_id": group, "member_ids": [actor]},
        {"_id": other_group, "member_ids": [ObjectId("000000000000000000000002")]},
    ]
    database["expenses"].documents = [
        {"group_id": group, "expense_date": "2026-02-01", "amount_cents": 1000},
        {"group_id": other_group, "expense_date": "2026-02-01", "amount_cents": 999},
    ]
    app.extensions["mongo"] = database
    return app.test_client(), group, other_group


def test_insights_endpoint_returns_published_fields_for_member():
    """The HTTP route retains the two fields published in API.md."""
    client, group, _ = insights_client()

    response = client.get(
        f"/api/groups/{group}/insights", headers={"Authorization": "Bearer valid"}
    )

    assert response.status_code == 200
    assert response.get_json() == {"total_cents": 1000, "expense_count": 1}


def test_insights_endpoint_rejects_bad_auth_and_cross_group_access():
    """The endpoint neither trusts an absent token nor leaks another group."""
    client, group, other_group = insights_client()

    missing_auth = client.get(f"/api/groups/{group}/insights")
    bad_token = client.get(
        f"/api/groups/{group}/insights", headers={"Authorization": "Bearer bad"}
    )
    denied = client.get(
        f"/api/groups/{other_group}/insights",
        headers={"Authorization": "Bearer valid"},
    )

    assert missing_auth.status_code == 401
    assert bad_token.status_code == 401
    assert denied.status_code == 403


def test_insights_endpoint_reports_unavailable_account_integration():
    """The endpoint does not substitute an unverified identity when auth is absent."""
    app = create_app()

    response = app.test_client().get(
        "/api/groups/000000000000000000000004/insights",
        headers={"Authorization": "Bearer valid"},
    )

    assert response.status_code == 503
    assert response.get_json() == {"error": "account_unavailable"}


def test_insights_endpoint_returns_client_errors_for_bad_path_and_filter():
    """Invalid route IDs and filter combinations are not server failures."""
    client, group, _ = insights_client()
    headers = {"Authorization": "Bearer valid"}

    unknown = client.get("/api/groups/not-an-id/insights", headers=headers)
    bad_filter = client.get(
        f"/api/groups/{group}/insights?month=2026-02&year=2026", headers=headers
    )

    assert unknown.status_code == 404
    assert bad_filter.status_code == 400
