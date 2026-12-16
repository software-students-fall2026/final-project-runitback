"""Run inside the disposable local replica set via tests/check_compose.sh."""

from concurrent.futures import ThreadPoolExecutor
import os
import secrets
from threading import Barrier, local
from unittest.mock import patch
from uuid import uuid4

from bson import ObjectId

from api.app import create_app
from api.repayment_store import MongoRepaymentStore
from api.repayments import departure_status
from api.seed_group import seed_group


class Dinner:
    """One disposable group backed by the normal application factory."""

    def __init__(self, app):
        self.app = app
        self.users = {}
        self.db = db = app.extensions["mongo"]
        self.store = MongoRepaymentStore(db)
        for name in ["brian", "mihir", "theo", "outsider"]:
            self.users[name] = self.call(
                "POST",
                "/auth/register",
                expected=201,
                payload={"username": name, "password": secrets.token_urlsafe(24)},
            )
        self.members = [
            self.users[name]["user_id"] for name in ("brian", "mihir", "theo")
        ]
        gid = seed_group(db, ["brian", "mihir", "theo"])
        assert gid == seed_group(db, ["brian", "mihir", "theo"])
        self.gid = gid
        self.group = group = "/groups/" + gid
        history, balances = group + "/repayments", group + "/balances"
        self.call("GET", balances, expected=401)
        for path in (
            group,
            balances,
            history,
            group + "/expenses",
            group + "/insights",
        ):
            self.call("GET", path, "outsider", 403)
        assert self.call("GET", "/groups", "outsider") == []
        assert self.call("GET", group, "theo")["names"][self.members[0]] == "brian"

    def call(self, method, path, actor=None, expected=200, **options):
        """Perform one request with no retry and no session logging."""
        key = options.get("key")
        headers = {}
        if actor:
            headers["Authorization"] = "Bearer " + self.users[actor]["session_id"]
        if key:
            headers["Idempotency-Key"] = key
        response = self.app.test_client().open(
            "/api" + path, method=method, headers=headers, json=options.get("payload")
        )
        assert response.status_code in (
            expected if isinstance(expected, tuple) else [expected]
        ), (method, path, response.status_code, expected)
        return response.get_json(silent=True)

    def bill(self, who, description, amount):
        """Save an equal split through Brian’s live API."""
        return self.call(
            "POST",
            self.group + "/expenses",
            who,
            201,
            payload={
                "amount_cents": amount,
                "payer_id": self.users[who]["user_id"],
                "description": description,
                "expense_date": "2026-12-16",
                "participant_ids": self.members,
                "split_type": "equal",
            },
            key=uuid4().hex,
        )

    def expenses(self):
        """Seed the two bills and undo a keyed third bill."""
        pizza = self.bill("brian", "Pizza", 6000)
        self.bill("mihir", "Cab", 3000)
        undone = self.bill("theo", "Undo", 1000)
        assert sum(row["amount_cents"] for row in undone["allocations"]) == 1000
        self.call(
            "DELETE",
            "/expenses/" + undone["id"],
            "theo",
            204,
            payload={"expected_version": 1},
        )
        assert self.db.expenses.count_documents({"deleted": True}) == 1

        return pizza

    def spending(self):
        """Compare both itemized history and aggregate spending."""
        rows = self.call("GET", self.group + "/expenses", "theo")
        info = self.call("GET", self.group + "/insights", "theo")
        assert info["total_cents"] == 9000 and info["expense_count"] == 2
        assert info["personal_share_cents"] == 3000 and len(rows) == 2
        return rows, info

    def net(self):
        """Return official balances by user ID."""
        return {
            r["user_id"]: r["balance_cents"]
            for r in self.call("GET", self.group + "/balances", "theo")
        }


def concurrent_send(dinner, transfer):
    """Force both payments to observe the same version before either writes."""
    history = dinner.group + "/repayments"
    barrier = Barrier(2)
    worker = local()
    save = MongoRepaymentStore.save_if_current
    version = dinner.store.read(dinner.gid).version

    def together(self, snapshot, payment, request):
        # A write conflict can cause a retry before the competing commit is visible.
        # Synchronize only the first attempt of each request.
        if not getattr(worker, "started", False):
            assert snapshot.version == version
            worker.started = True
            barrier.wait(timeout=30)
        return save(self, snapshot, payment, request)

    keys = [str(uuid4()), str(uuid4())]

    def send(key):
        return dinner.call(
            "POST", history, "theo", (201, 409), payload=transfer, key=key
        )

    with patch.object(
        MongoRepaymentStore, "save_if_current", together
    ), ThreadPoolExecutor(2) as pool:
        results = list(pool.map(send, keys))
    assert results.count({"error": "overpayment"}) == 1
    which = next(i for i, r in enumerate(results) if "id" in r)
    payment = results[which]
    assert (
        dinner.call("POST", history, "theo", 200, payload=transfer, key=keys[which])
        == payment
    )
    return payment


def rollback(dinner, pizza, before):
    """Neither a delete nor an edit may invalidate a reservation."""
    pizza_path = "/expenses/" + pizza["id"]
    version = dinner.store.read(dinner.gid).version
    for method, body in [("DELETE", {}), ("PATCH", {"amount_cents": 1500})]:
        failure = dinner.call(
            method, pizza_path, "brian", 409, payload=dict(body, expected_version=1)
        )
        assert failure["error"] == "pending_repayment"
        assert (
            dinner.store.read(dinner.gid).version == version
            and dinner.spending() == before
        )


def settle(dinner, payment, transfer, before):
    """Repeated receipt and a separate direct payment settle only once."""
    brian, mihir, theo = dinner.members
    history = dinner.group + "/repayments"
    confirm = "/repayments/" + payment["id"] + "/confirm"
    dinner.call("POST", confirm, "theo", 403)
    dinner.call("POST", confirm, "outsider", 403)
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda _: dinner.call("POST", confirm, "brian"), range(2)))
    assert rows[0] == rows[1] and rows[0]["status"] == "confirmed"
    assert dinner.net() == {theo: -1000, mihir: 0, brian: 1000}
    dinner.call(
        "POST",
        history,
        "brian",
        201,
        payload=dict(transfer, amount_cents=1000),
        key=str(uuid4()),
    )
    assert (
        dinner.net() == dict.fromkeys(dinner.members, 0) and dinner.spending() == before
    )
    assert departure_status(dinner.store.read(dinner.gid), theo).can_leave
    assert len(dinner.call("GET", history, "theo")) == 2
    print(
        "Expense rollback, repeated confirmation, direct receipt and $0 settlement passed",
        flush=True,
    )


def check_removal(dinner, payment, transfer):
    """A stale snapshot and a valid session cannot bypass removal."""
    theo = transfer["payer_id"]
    history, balances = dinner.group + "/repayments", dinner.group + "/balances"
    stale = dinner.store.read(dinner.gid)
    dinner.db.groups.update_one(
        {"_id": ObjectId(dinner.gid)},
        {"$pull": {"member_ids": ObjectId(theo)}, "$inc": {"ledger_version": 1}},
    )
    assert not dinner.store.save_if_current(
        stale, dict(payment, id=str(ObjectId())), (theo, str(uuid4()))
    )
    dinner.call("GET", balances, "theo", 403)
    dinner.call("POST", history, "theo", 403, payload=transfer, key=str(uuid4()))
    dinner.call("POST", "/auth/logout", "brian", 204)
    dinner.call("GET", balances, "brian", 401)
    print("Membership change, stale write and revocation passed", flush=True)


def check(app):
    """Run the protected group flow on the disposable replica."""
    dinner = Dinner(app)
    pizza = dinner.expenses()
    brian, mihir, theo = dinner.members
    before = dinner.spending()
    initial = dinner.net()
    assert initial == {brian: 3000, mihir: 0, theo: -3000}
    assert not departure_status(dinner.store.read(dinner.gid), theo).can_leave
    print("Group auth, allocations, keyed Undo and $90 Insights passed", flush=True)
    transfer = {"payer_id": theo, "recipient_id": brian, "amount_cents": 2000}
    payment = concurrent_send(dinner, transfer)
    assert dinner.net() == initial
    assert dinner.call("GET", dinner.group + "/repayments", "theo") == [payment]
    assert departure_status(dinner.store.read(dinner.gid), brian).pending
    assert dinner.spending() == before
    print(
        "Concurrent $20 requests against $30 reserved once, retry unchanged", flush=True
    )
    rollback(dinner, pizza, before)
    settle(dinner, payment, transfer, before)
    check_removal(dinner, payment, transfer)


if __name__ == "__main__":
    if os.getenv("RUNITBACK_LOCAL_SEED") != "1":
        raise SystemExit("Requires isolated local Compose.")
    os.environ["MONGO_DBNAME"] = "runitback_check_" + uuid4().hex
    check(create_app())
