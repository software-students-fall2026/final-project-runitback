"""Exercise both HTTP reads with a membership change between MongoDB queries."""

from contextlib import nullcontext
from unittest.mock import MagicMock, patch

import pytest
from bson import ObjectId
from pymongo.errors import PyMongoError

from api.app import create_app
from api.expense_routes import create_expense_blueprint
from api.expense_store import prepare_expense
from api.tests.test_expense_routes import A, B, BILL, DATA, GROUP


@pytest.fixture(name="reader")
def reader_fixture():
    """Keep authentication fixed and exercise the real handlers."""
    app = create_app(register_expenses=False)
    app.register_blueprint(create_expense_blueprint(lambda: A, None))
    app.extensions["mongo"].client.close()
    db = MagicMock()
    db.__getitem__.side_effect = lambda name: getattr(db, name)
    app.extensions["mongo"] = db
    with patch("api.group_access.require_session", return_value=A):
        yield app.test_client(), db


@pytest.mark.parametrize("page", ["expenses", "insights"])
@pytest.mark.parametrize("change", ["remove", "rejoin", "delete", "unchanged"])
def test_membership_snapshot(reader, page, change):
    """A read can finish at the old snapshot but cannot mix two group states."""
    client, db = reader
    bill = prepare_expense(GROUP, A, DATA)
    bill["_id"] = BILL
    group = {"_id": GROUP, "member_ids": [A, B]}
    token = object()
    bills = [bill]
    db.client.start_session.side_effect = lambda snapshot=False: nullcontext(
        token if snapshot else None
    )
    db.groups.find_one.return_value = group

    def read_bills(_query, *, session=None):
        before = bills.copy()
        if db.expenses.find.call_count == 1:
            # A separate writer changes the group after the membership lookup.
            if change != "unchanged":
                db.groups.find_one.return_value = {"_id": GROUP, "member_ids": [B]}
            if change == "delete":
                db.groups.find_one.return_value = None
                bills.clear()
            else:
                bills.append(dict(bill, _id=ObjectId(), amount_cents=9000))
                if change == "rejoin":
                    db.groups.find_one.return_value = group
        pinned = db.groups.find_one.call_args.kwargs.get("session")
        rows = before if session is pinned is token else bills
        cursor = MagicMock()
        cursor.__iter__.return_value = rows
        cursor.sort.return_value = rows
        return cursor

    db.expenses.find.side_effect = read_bills
    path = f"/api/groups/{GROUP}/{page}"
    response = client.get(path)
    assert db.groups.find_one.call_args.kwargs.get("session") is None
    if change in ("remove", "delete"):
        status = 403 if change == "remove" else 404
        assert response.status_code == status
        assert set(response.json) == {"error"}
        assert client.get(path).status_code == status
        return
    assert response.status_code == 200
    if page == "expenses":
        assert [row["amount_cents"] for row in response.json] == [1000]
    else:
        assert response.json["total_cents"] == 1000
    fresh = client.get(path)
    assert fresh.status_code == 200
    if page == "expenses":
        assert len(fresh.json) == 2
    else:
        assert fresh.json["total_cents"] == 10000


@pytest.mark.parametrize("page", ["expenses", "insights"])
def test_snapshot_failure(reader, page):
    """A snapshot outage must not fall back to an unprotected read."""
    client, db = reader
    db.groups.find_one.return_value = {"_id": GROUP, "member_ids": [A]}
    db.client.start_session.side_effect = PyMongoError("snapshot unavailable")
    assert client.get(f"/api/groups/{GROUP}/{page}").status_code == 503
    db.expenses.find.assert_not_called()
