"""Serialize expense and repayment writes on the same MongoDB group version."""

from collections import Counter
from contextlib import contextmanager
from functools import partial
from types import SimpleNamespace

from pymongo.errors import OperationFailure

from api.expense_store import ExpenseWriteError
from api.repayment_store import MongoRepaymentStore


def check_reservations(snapshot):
    """An expense edit must not strand an already pending payment."""
    outgoing, incoming = Counter(), Counter()
    for row in snapshot.repayments.values():
        if row["status"] == "pending":
            outgoing[row["payer_id"]] += row["amount_cents"]
            incoming[row["recipient_id"]] += row["amount_cents"]
    if not (outgoing or incoming):
        return
    net = {r["user_id"]: r["balance_cents"] for r in snapshot.balances()}
    for uid, cents in outgoing.items():
        if -net.get(uid, 0) < cents:
            raise ExpenseWriteError("pending_repayment", 409)
    for uid, cents in incoming.items():
        if net.get(uid, 0) < cents:
            raise ExpenseWriteError("pending_repayment", 409)


@contextmanager
def expense_transaction(database, group_id, members):
    """Recheck membership and roll back changes that invalidate reservations."""
    try:
        with database.client.start_session() as session, session.start_transaction():
            # Keep Brian's store contract. All four mutations share this transaction.
            # Create indexes before the first in-session command fixes the snapshot.
            collection = database.expenses
            yield SimpleNamespace(
                create_index=collection.create_index,
                insert_one=partial(collection.insert_one, session=session),
                update_one=partial(collection.update_one, session=session),
                delete_one=partial(collection.delete_one, session=session),
                replace_one=partial(collection.replace_one, session=session),
            )
            changed = database.groups.update_one(
                {
                    "_id": group_id,
                    "member_ids": {"$all": list(members), "$size": len(members)},
                },
                {"$inc": {"ledger_version": 1}},
                session=session,
            )
            if changed.matched_count != 1:
                raise ExpenseWriteError("expense_conflict", 409)
            snapshot = MongoRepaymentStore(database).read_in_session(
                str(group_id), session
            )
            check_reservations(snapshot)
    except OperationFailure as error:
        if error.code == 112 and not error.has_error_label(
            "UnknownTransactionCommitResult"
        ):
            raise ExpenseWriteError("expense_conflict", 409) from error
        raise
