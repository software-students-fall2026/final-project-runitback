"""Run only in the disposable stack started by check_compose.sh."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

from bson import ObjectId
from pymongo.errors import NetworkTimeout

from api import expense_store as store
from api.app import create_app
from api.balances import calculate_balances
from api.expense_routes import create_expense_blueprint
from api.ledger import expense_transaction


def check_undo(app, original, data):
    """Undo the edited bill, keeping the second identical purchase active."""
    client = app.test_client()
    bills = app.extensions["mongo"].expenses
    group = original["group_id"]
    path = f"/api/expenses/{original['_id']}"
    history = f"/api/groups/{group}/expenses"
    assert client.delete(path, json={"expected_version": 1}).status_code == 409
    assert len(client.get(history).json) == 2
    for status in (204, 404):
        assert client.delete(path, json={"expected_version": 2}).status_code == status
    marker = bills.find_one({"_id": original["_id"]})
    assert marker == {
        "_id": original["_id"],
        "group_id": group,
        "creator_id": original["creator_id"],
        "submission_key": original["submission_key"],
        "deleted": True,
    }
    delayed = client.post(
        history, json=data, headers={"Idempotency-Key": marker["submission_key"]}
    )
    assert (
        delayed.status_code == 409 and delayed.json["error"] == "submission_key_reused"
    )
    assert bills.find_one({"_id": original["_id"]}) == marker
    (active,) = client.get(history).json
    assert active["id"] != str(original["_id"]) and active["amount_cents"] == 1000
    query = store.active_expense_query(group)
    assert bills.count_documents(query) == 1
    assert sum(row["amount_cents"] for row in bills.find(query)) == 1000
    balances = calculate_balances(group, data["participant_ids"], bills.find(query), [])
    assert [row["balance_cents"] for row in balances] == [666, -333, -333]
    print(
        "Stale and repeated Undo, delayed replay, history, balances and active totals passed"
    )


def check_submissions(data):
    """Race separate HTTP clients against real MongoDB using a controlled identity."""
    app = create_app(register_expenses=False)
    db = app.extensions["mongo"]
    group = ObjectId()
    actor = ObjectId(data["payer_id"])
    members = [ObjectId(uid) for uid in data["participant_ids"]]
    db.groups.insert_one({"_id": group, "owner_id": actor, "member_ids": members})
    app.register_blueprint(create_expense_blueprint(lambda: actor, expense_transaction))
    key = "a" * 32
    barrier = Barrier(2)

    def submit(payload, submission=key):
        return app.test_client().post(
            f"/api/groups/{group}/expenses",
            json=payload,
            headers={"Idempotency-Key": submission},
        )

    def concurrent_submit(_):
        barrier.wait(timeout=10)
        return submit(data)

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(concurrent_submit, range(2)))
    assert sorted(reply.status_code for reply in replies) == [201, 409]
    assert db.expenses.count_documents({"group_id": group}) == 1
    conflict = submit(dict(data, amount_cents=2222))
    assert conflict.status_code == 409 and conflict.json == {
        "error": "submission_key_reused"
    }
    original = db.expenses.find_one({"group_id": group})
    assert original["amount_cents"] == data["amount_cents"] and original["version"] == 1
    second = submit(data, "b" * 32)
    assert second.status_code == 201 and second.json["id"] != str(original["_id"])
    assert db.expenses.count_documents({"group_id": group}) == 2
    store.edit_expense(db.expenses, original, actor, 1, {"amount_cents": 1100})
    assert submit(data).status_code == 409
    assert db.expenses.find_one({"_id": original["_id"]})["amount_cents"] == 1100
    check_undo(app, original, data)
    store.create_expense(db.expenses, group, members[1], data, key)
    store.create_expense(db.expenses, ObjectId(), actor, data, key)
    print(
        "Concurrent submissions, different keys, conflicts, edit and key scope passed"
    )


def check():
    """Verify real conditional writes and simulate a lost acknowledgement."""
    bills = create_app().extensions["mongo"].expenses
    group, other = ObjectId(), ObjectId()
    users = [str(ObjectId()) for _ in range(3)]
    actor = users[0]
    data = {
        "description": "Dinner",
        "expense_date": "2026-12-15",
        "amount_cents": 1000,
        "payer_id": actor,
        "participant_ids": users,
        "split_type": "equal",
    }
    first = store.create_expense(bills, group, actor, data)
    store.create_expense(bills, other, actor, data)
    (original,) = store.list_expenses(bills, group)
    assert original["_id"] == first["_id"]
    store.edit_expense(bills, original, actor, 1, {"amount_cents": 1100})
    for operation, args in [
        (store.edit_expense, ({"amount_cents": 1200},)),
        (store.delete_expense, ()),
    ]:
        try:
            operation(bills, original, actor, 1, *args)
        except store.ExpenseWriteError as exc:
            assert exc.status == 409
        else:
            raise AssertionError("Stale write succeeded")

    (saved,) = store.list_expenses(bills, group)
    assert saved["amount_cents"] == 1100 and saved["version"] == 2
    assert [row["amount_cents"] for row in saved["allocations"]] == [367, 367, 366]

    def lose_reply(query, update):
        assert bills.update_one(query, update).matched_count == 1
        raise NetworkTimeout("lost reply")

    uncertain = Mock()
    uncertain.update_one.side_effect = lose_reply
    try:
        store.edit_expense(uncertain, saved, actor, 2, {"amount_cents": 1200})
    except store.ExpenseWriteError as exc:
        assert exc.status == 503 and str(exc) == "expense_reload_required"
    else:
        raise AssertionError("Unconfirmed write reported success")
    uncertain.update_one.assert_called_once()
    (latest,) = store.list_expenses(bills, group)
    assert latest["version"] == 3 and latest["amount_cents"] == 1200
    assert [row["amount_cents"] for row in latest["allocations"]] == [400, 400, 400]
    store.delete_expense(bills, latest, actor, 3)
    assert not list(store.list_expenses(bills, group))
    assert len(list(store.list_expenses(bills, other))) == 1
    check_submissions(data)
    print("Expense isolation, stale edits and deletes, reload and deletion passed")


if __name__ == "__main__":
    check()
