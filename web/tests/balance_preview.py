"""Local Dinner fixtures. Run python -m web.tests.balance_preview [theo|brian|mihir]."""

from argparse import ArgumentParser
from copy import deepcopy
from uuid import uuid4

from flask import Flask, session

from web.balance_page import balance_page, has_pending_receipt

BRIAN, MIHIR, THEO, DINNER, PAYMENT = (f"{n:024x}" for n in (1, 2, 3, 4, 6))
NAMES = {BRIAN: "Brian", MIHIR: "Mihir", THEO: "Theo"}
GROUP = {"id": DINNER, "name": "Dinner", "member_ids": list(NAMES), "names": NAMES}
BASE = f"/api/groups/{DINNER}"
PENDING = {
    "id": PAYMENT,
    "group_id": DINNER,
    "payer_id": THEO,
    "recipient_id": BRIAN,
    "amount_cents": 1000,
    "status": "pending",
    "created_at": "2026-12-16T01:00:00Z",
    "confirmed_at": None,
}


class DinnerAPI:
    """In-memory responses for one preview. Only explicit submissions change them."""

    def __init__(self, actor):
        self.actor = actor
        # $60 pizza paid by Brian and $30 cab paid by Mihir, split equally.
        self.net = {BRIAN: 3000, MIHIR: 0, THEO: -3000}
        self.history = [PENDING.copy()]
        self.submissions = {}

    def _confirm(self, row):
        if row["status"] == "pending":
            row.update(status="confirmed", confirmed_at="2026-12-16T01:30:00Z")
            self.net[row["payer_id"]] += row["amount_cents"]
            self.net[row["recipient_id"]] -= row["amount_cents"]

    def record(self, data, key):
        """Replay this fixture's previous response only for an identical entry."""
        if key in self.submissions:
            saved = self.submissions[key]
            if any(saved[k] != v for k, v in data.items()):
                return 409, {"error": "request_conflict"}
            return 200, saved.copy()
        if has_pending_receipt(self.history, DINNER, self.actor, data):
            return 409, {"error": "request_conflict"}
        row = {
            **data,
            "id": uuid4().hex[:24],
            "group_id": DINNER,
            "created_at": "2026-12-16T01:15:00Z",
            "confirmed_at": None,
            "status": "pending",
        }
        if self.actor == row["recipient_id"]:
            self._confirm(row)
        self.history.append(row)
        self.submissions[key] = row
        return 201, row.copy()

    def __call__(self, method, path, **options):
        if method == "GET" and path == BASE + "/balances":
            return 200, [
                {"user_id": uid, "balance_cents": cents}
                for uid, cents in self.net.items()
            ]
        if method == "GET" and path == BASE + "/repayments":
            return 200, deepcopy(self.history)
        if method == "POST" and path == BASE + "/repayments":
            return self.record(options["json"], options["headers"]["Idempotency-Key"])
        for row in self.history:
            if method == "POST" and path == f"/api/repayments/{row['id']}/confirm":
                if self.actor != row["recipient_id"]:
                    return 403, {"error": "forbidden"}
                self._confirm(row)
                return 200, row.copy()
        raise AssertionError(f"Unexpected preview call: {method} {path}")


def create_app(scenario="theo", api=None):
    """Choose a fixture identity on the server, independent of form or query input."""
    actor = {"theo": THEO, "brian": BRIAN, "mihir": MIHIR}.get(scenario, THEO)
    app = Flask("web")
    app.config.update(TESTING=True, SECRET_KEY=uuid4().bytes)
    if api is None:
        api = DinnerAPI(actor)
        if scenario == "empty":
            api.net.clear()
            api.history.clear()

    @app.route("/", methods=["GET", "POST"])
    def preview():
        user_id = session.setdefault("user_id", actor)
        return balance_page({**GROUP, "user_id": user_id}, api)

    return app


if __name__ == "__main__":
    parser = ArgumentParser(description="Local RunItBack balances preview")
    parser.add_argument(
        "scenario",
        choices=("theo", "brian", "mihir", "empty"),
        default="theo",
        nargs="?",
    )
    create_app(parser.parse_args().scenario).run(
        host="127.0.0.1", port=5084, load_dotenv=False, use_reloader=False
    )
