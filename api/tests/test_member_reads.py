"""Exercise expense history with a membership change between MongoDB queries."""

from contextlib import nullcontext
from unittest.mock import MagicMock

import pytest
from bson import ObjectId
from pymongo.errors import PyMongoError

from api.app import create_app
from api.expense_routes import create_expense_blueprint
from api.expense_store import prepare_expense
from api.tests.test_expense_routes import A, B, BILL, DATA, GROUP


@pytest.fixture(name="reader")
def reader_fixture():
    """Keep authentication fixed and exercise the history handler."""
    app = create_app(register_expenses=False)
    app.register_blueprint(create_expense_blueprint(lambda: A, None))
    app.extensions["mongo"].client.close()
    db = MagicMock()
    app.extensions["mongo"] = db
    return app.test_client(), db


@pytest.mark.parametrize("change", ["remove", "rejoin", "delete"])
def test_membership_snapshot(reader, change):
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
        cursor.sort.return_value = rows
        return cursor

    db.expenses.find.side_effect = read_bills
    path = f"/api/groups/{GROUP}/expenses"
    response = client.get(path)
    assert response.status_code == 200
    assert [row["amount_cents"] for row in response.json] == [1000]
    if change == "rejoin":
        fresh = client.get(path)
        assert fresh.status_code == 200
        assert len(fresh.json) == 2
    else:
        assert client.get(path).status_code == (404 if change == "delete" else 403)


def test_snapshot_failure(reader):
    """A snapshot outage must not fall back to an unprotected read."""
    client, db = reader
    db.groups.find_one.return_value = {"_id": GROUP, "member_ids": [A]}
    db.client.start_session.side_effect = PyMongoError("snapshot unavailable")
    assert client.get(f"/api/groups/{GROUP}/expenses").status_code == 503
    db.expenses.find.assert_not_called()
