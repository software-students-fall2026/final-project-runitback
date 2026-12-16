"""Run only in the disposable stack started by check_compose.sh."""

from unittest.mock import Mock

from bson import ObjectId
from pymongo.errors import NetworkTimeout

from api import expense_store as store
from api.app import create_app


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
    print("Expense isolation, stale edits and deletes, reload and deletion passed")


if __name__ == "__main__":
    check()
