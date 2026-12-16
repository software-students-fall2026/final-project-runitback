"""HTTP tests for the Insights endpoint authorization boundary."""

from unittest.mock import Mock, patch

import pytest
from bson import ObjectId
from pymongo.errors import PyMongoError
from flask import abort, make_response, request
from api.insights import detailed_group_insights

from api.app import create_app
from api.tests.test_insights_calculations import insight_database


def _validator():
    if request.headers.get("Authorization") == "Bearer valid":
        return ObjectId("000000000000000000000001")
    return abort(make_response({"error": "invalid_session"}, 401))


def _outage():
    abort(make_response({"error": "account_unavailable"}, 503))


def insights_client():
    """Create an app using IDs compatible with the future Mongo collections."""
    actor = ObjectId("000000000000000000000001")
    group = ObjectId("000000000000000000000004")
    other_group = ObjectId("000000000000000000000007")
    app = create_app()
    database = insight_database()
    database["groups"].documents = [
        {"_id": group, "member_ids": [actor]},
        {"_id": other_group, "member_ids": [ObjectId("000000000000000000000002")]},
    ]
    database["expenses"].documents = [
        {
            "group_id": group,
            "expense_date": "2026-02-01",
            "amount_cents": 1000,
            "payer_id": ObjectId("000000000000000000000002"),
            "allocations": [],
        },
        {"group_id": other_group, "expense_date": "2026-02-01", "amount_cents": 999},
    ]
    app.extensions["mongo"] = database
    return app.test_client(), group, other_group


@patch("api.group_access.require_session", _validator)
def test_insights_endpoint_returns_published_fields_for_member():
    """The HTTP route retains the two fields published in API.md."""
    client, group, _ = insights_client()

    response = client.get(
        f"/api/groups/{group}/insights", headers={"Authorization": "Bearer valid"}
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["total_cents"] == 1000
    assert body["expense_count"] == 1
    assert body["group_spending_cents"] == 1000
    assert body["personal_share_cents"] == 0
    assert body["amount_paid_cents"] == 0


@patch("api.group_access.require_session", _validator)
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


@pytest.mark.parametrize("removed,status", [(True, 403), (False, 200)])
@patch("api.group_access.require_session", _validator)
def test_expense_added_during_read(removed, status):
    """Only current members receive totals from the initial snapshot."""
    client, group, _ = insights_client()
    database = client.application.extensions["mongo"]
    expenses, read = database["expenses"], database["expenses"].find

    def late_read(query, *, session):
        before = read(query, session=session)
        if removed:
            database["groups"].documents[0]["member_ids"] = []
        expenses.documents.append({**expenses.documents[0], "amount_cents": 777})
        yield from before

    with patch.object(expenses, "find", late_read):
        response = client.get(
            f"/api/groups/{group}/insights", headers={"Authorization": "Bearer valid"}
        )
    assert response.status_code == status
    if removed:
        assert response.get_json() == {"error": "forbidden"}
    else:
        assert response.get_json()["total_cents"] == 1000


@patch("api.group_access.require_session", _outage)
def test_insights_endpoint_reports_unavailable_account_integration():
    """The endpoint does not substitute an unverified identity when auth is absent."""
    app = create_app()

    response = app.test_client().get(
        "/api/groups/000000000000000000000004/insights",
        headers={"Authorization": "Bearer valid"},
    )

    assert response.status_code == 503
    assert response.get_json() == {"error": "account_unavailable"}


@patch("api.group_access.require_session", _validator)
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


def test_insights_metrics_accept_string_actor_id():
    """Personal metrics work when authentication returns a string ID."""

    actor = ObjectId("000000000000000000000001")
    group = ObjectId("000000000000000000000004")
    database = insight_database()

    database["groups"].documents = [{"_id": group, "member_ids": [actor]}]
    database["expenses"].documents = [
        {
            "group_id": group,
            "expense_date": "2026-02-01",
            "amount_cents": 1000,
            "payer_id": actor,
            "allocations": [{"user_id": actor, "amount_cents": 1000}],
        }
    ]

    result = detailed_group_insights(database, group, str(actor))

    assert result["personal_share_cents"] == 1000
    assert result["amount_paid_cents"] == 1000


def test_insights_session_database_failure():
    """Session database outages return a generic JSON 503."""
    client, group, _ = insights_client()
    database = client.application.extensions["mongo"]
    database["sessions"] = Mock()
    database["sessions"].find_one.side_effect = PyMongoError("internal detail")

    response = client.get(
        f"/api/groups/{group}/insights",
        headers={"Authorization": "Bearer " + "x" * 43},
    )

    assert response.status_code == 503
    assert response.get_json() == {"error": "account_unavailable"}
    assert response.cache_control.no_store


@pytest.mark.parametrize("failure", ["group", "query", "cursor"])
@patch("api.group_access.require_session", _validator)
def test_insights_database_failure(failure):
    """Database read failures never expose internal details."""
    client, group, _ = insights_client()
    database = client.application.extensions["mongo"]
    error = PyMongoError("internal detail")

    def broken_cursor():
        yield database["expenses"].documents[0]
        raise error

    if failure == "group":
        database["groups"].find_one = Mock(side_effect=error)
    elif failure == "query":
        database["expenses"].find = Mock(side_effect=error)
    else:
        database["expenses"].find = Mock(return_value=broken_cursor())

    response = client.get(
        f"/api/groups/{group}/insights",
        headers={"Authorization": "Bearer valid"},
    )

    assert response.status_code == 503
    assert response.get_json() == {"error": "unavailable"}
    assert response.cache_control.no_store
