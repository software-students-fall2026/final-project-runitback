"""Run inside the disposable local replica set via tests/check_compose.sh."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from time import sleep
from unittest.mock import patch
from uuid import uuid4

from pymongo.collection import Collection

from api.app import create_app
from api.groups import ensure_indexes


class Friends:
    """Accounts and groups created through the normal HTTP routes."""

    def __init__(self, app):
        self.app, self.tokens, self.ids = app, {}, {}
        for name in ("alex", "bea", "cam"):
            body = {"username": name, "password": secrets.token_urlsafe(24)}
            row = self.call(None, "POST", "/auth/register", 201, body=body)
            self.tokens[name], self.ids[name] = row["session_id"], row["user_id"]

    def send(self, who, method, path, **options):
        """Return the response without checking its status."""
        headers = {"Authorization": f"Bearer {self.tokens[who]}"} if who else {}
        if "key" in options:
            headers["Idempotency-Key"] = options["key"]
        client = self.app.test_client()
        return client.open(
            "/api" + path, method=method, headers=headers, json=options.get("body")
        )

    def call(self, who, method, path, expected=200, **options):
        """Require one status and return the JSON body."""
        reply = self.send(who, method, path, **options)
        assert reply.status_code == expected, (method, path, reply.status_code)
        return reply.get_json(silent=True)

    def group(self):
        """Alex owns a group that Bea and Cam joined by code."""
        group = self.call("alex", "POST", "/groups", 201, body={"name": "Dinner"})
        for name in ("bea", "cam"):
            body = {"invite_code": group["invite_code"]}
            self.call(name, "POST", "/groups/join", body=body)
        return group

    def bill(self, group, payer, *people):
        """Send an equal split without checking the result."""
        body = {
            "amount_cents": 1000 * len(people),
            "payer_id": self.ids[payer],
            "description": "Pizza",
            "expense_date": "2026-12-16",
            "participant_ids": [self.ids[name] for name in people],
            "split_type": "equal",
        }
        path = f"/groups/{group['id']}/expenses"
        return self.send(payer, "POST", path, body=body, key=uuid4().hex)


def check_settling(friends):
    """Removal waits for a confirmed payment, then ends access for good."""
    group = friends.group()
    path, ids = f"/groups/{group['id']}", friends.ids
    bea = f"{path}/members/{ids['bea']}"
    assert friends.bill(group, "alex", "alex", "bea").status_code == 201
    assert friends.call("alex", "DELETE", bea, 409)["error"] == "unsettled_balance"
    transfer = {"payer_id": ids["bea"], "recipient_id": ids["alex"]}
    transfer["amount_cents"] = 1000
    paid = friends.call(
        "bea", "POST", f"{path}/repayments", 201, body=transfer, key=str(uuid4())
    )
    assert friends.call("bea", "DELETE", bea, 409)["error"] == "pending_repayment"
    friends.call("alex", "POST", f"/repayments/{paid['id']}/confirm")
    friends.call("cam", "DELETE", bea, 403)
    friends.call("alex", "DELETE", bea, 204)
    for page in ("", "/expenses", "/balances", "/insights"):
        friends.call("bea", "GET", path + page, 403)
    old = {"invite_code": group["invite_code"]}
    friends.call("bea", "POST", "/groups/join", 404, body=old)
    # The people who stay keep the full history and a zero balance.
    assert len(friends.call("cam", "GET", f"{path}/expenses")) == 1
    rows = friends.call("cam", "GET", f"{path}/balances")
    assert {row["balance_cents"] for row in rows} == {0}
    assert friends.call("cam", "GET", f"{path}/insights")["total_cents"] == 2000
    assert friends.bill(group, "alex", "alex", "bea").status_code == 400
    print("Settled removal, lost access, new code and kept history passed", flush=True)


def check_leaving(friends):
    """Members can leave and return, but the owner has to stay."""
    group = friends.group()
    members = f"/groups/{group['id']}/members/"
    friends.call("cam", "DELETE", members + friends.ids["cam"], 204)
    friends.call("cam", "DELETE", members + friends.ids["cam"], 403)
    friends.call("alex", "DELETE", members + friends.ids["alex"], 409)
    code = {"invite_code": group["invite_code"]}
    assert len(friends.call("cam", "POST", "/groups/join", body=code)["members"]) == 3
    print("Leaving, rejoining and keeping the owner passed", flush=True)


def race(friends, group, path, lead):
    """Save a bill that leaves Bea owing while deleting a path.

    The deletion starts first by the given lead in seconds. A negative lead
    starts the bill first.
    """

    def late(delay, action, *args):
        sleep(max(delay, 0))
        return action(*args).status_code

    with ThreadPoolExecutor(2) as pool:
        bill = pool.submit(late, lead, friends.bill, group, "alex", "alex", "bea")
        gone = pool.submit(late, -lead, friends.send, "alex", "DELETE", path)
        return bill.result(), gone.result()


def check_race(friends, rounds=25):
    """Never let a bill and a removal that happen together both succeed."""
    outcomes = set()
    for step in range(rounds):
        group = friends.group()
        bea = friends.ids["bea"]
        path = f"/groups/{group['id']}"
        # Leads from -96 to 96 ms let each side win some rounds.
        lead = (step - rounds // 2) * 0.008
        result = race(friends, group, f"{path}/members/{bea}", lead)
        assert result[0] in (201, 400, 403, 409) and result[1] in (204, 409), result
        assert result != (201, 204), "a removed member owes money"
        stayed = bea in friends.call("alex", "GET", path)["member_ids"]
        assert stayed == (result[1] == 409)
        outcomes.add(result)
    assert {result[1] for result in outcomes} == {204, 409}, outcomes
    print(f"{rounds} simultaneous bills and removals passed: {sorted(outcomes)}")


def check_deleting(friends):
    """Delete a group only once it is settled, and leave other groups alone."""
    kept, group = friends.group(), friends.group()
    path = f"/groups/{group['id']}"
    for saved in (kept, group):
        assert friends.bill(saved, "alex", "alex", "bea").status_code == 201
    friends.call("bea", "DELETE", path, 403)
    assert friends.call("alex", "DELETE", path, 409)["error"] == "unsettled_balance"
    receipt = {"payer_id": friends.ids["bea"], "recipient_id": friends.ids["alex"]}
    receipt["amount_cents"] = 1000
    friends.call(
        "alex", "POST", f"{path}/repayments", 201, body=receipt, key=str(uuid4())
    )
    friends.call("alex", "DELETE", path, 204)
    friends.call("alex", "GET", path, 403)
    assert len(friends.call("cam", "GET", f"/groups/{kept['id']}/expenses")) == 1
    print("Settled deletion passed", flush=True)


def check_delete_race(friends, rounds=25):
    """Never save a bill in a group that is deleted at the same moment."""
    outcomes = set()
    for step in range(rounds):
        group = friends.group()
        lead = (step - rounds // 2) * 0.008
        result = race(friends, group, f"/groups/{group['id']}", lead)
        assert result[0] in (201, 403, 404, 409) and result[1] in (204, 409), result
        assert result != (201, 204), "a bill was saved in a deleted group"
        outcomes.add(result)
    assert {result[1] for result in outcomes} == {204, 409}, outcomes
    database = friends.app.extensions["mongo"]
    groups = database.groups.distinct("_id")
    for name in ("expenses", "repayments"):
        assert not database[name].count_documents({"group_id": {"$nin": groups}})
    print(f"{rounds} simultaneous bills and deletions passed: {sorted(outcomes)}")


def check_reads(friends):
    """Check both access at the end of a read and the original bill snapshot."""
    for route in ("expenses", "insights"):
        for change in ("remove", "rejoin", "unchanged"):
            check_one_read(friends, route, change)


def check_one_read(friends, route, change):
    """Change the group after its initial lookup, before MongoDB reads bills."""
    group = friends.group()
    path = f"/groups/{group['id']}"
    bea = f"{path}/members/{friends.ids['bea']}"
    assert friends.bill(group, "alex", "alex", "cam").status_code == 201
    find = Collection.find
    changed = False

    def late_find(rows, *args, **kwargs):
        nonlocal changed
        if rows.name == "expenses" and not changed:
            changed = True
            if change == "remove":
                friends.call("alex", "DELETE", bea, 204)
            if change == "rejoin":
                friends.call("bea", "DELETE", bea, 204)
            assert friends.bill(group, "alex", "alex", "cam").status_code == 201
            if change == "rejoin":
                code = {"invite_code": group["invite_code"]}
                friends.call("bea", "POST", "/groups/join", body=code)
        return find(rows, *args, **kwargs)

    status = 403 if change == "remove" else 200
    with patch.object(Collection, "find", late_find):
        first = friends.call("bea", "GET", f"{path}/{route}", status)
    assert changed
    fresh = friends.call("bea", "GET", f"{path}/{route}", status)
    if change == "remove":
        assert first == fresh == {"error": "forbidden"}
    elif route == "expenses":
        assert (len(first), len(fresh)) == (1, 2)
    else:
        assert (first["total_cents"], fresh["total_cents"]) == (2000, 4000)
    print(f"{route} during {change} passed", flush=True)


if __name__ == "__main__":
    if os.getenv("RUNITBACK_LOCAL_SEED") != "1":
        raise SystemExit("Requires isolated local Compose.")
    os.environ["MONGO_DBNAME"] = "runitback_check_" + uuid4().hex
    api = create_app()
    ensure_indexes(api.extensions["mongo"].groups)
    FRIENDS = Friends(api)
    check_settling(FRIENDS)
    check_leaving(FRIENDS)
    check_race(FRIENDS)
    check_deleting(FRIENDS)
    check_delete_race(FRIENDS)
    check_reads(FRIENDS)
