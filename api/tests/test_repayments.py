"""Exercise repayment decisions without Flask, MongoDB or the dinner JSON fixture."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
from threading import Barrier, Lock
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from bson import ObjectId

from api.repayments import GroupSnapshot, Repayments, departure_status, has_pending
from api.splits import is_user_id

BRIAN, MIHIR, THEO, DINNER, OTHER, PAYMENT = [f"{i:024x}" for i in range(1, 7)]
MEMBERS = [BRIAN, MIHIR, THEO]
SENT = "2026-12-16T01:00:00Z"
RECEIVED = "2026-12-16T02:00:00Z"
FORBIDDEN = ({"error": "forbidden"}, 403)
CONFLICT = ({"error": "request_conflict"}, 409)
OVERPAYMENT = ({"error": "overpayment"}, 409)
MISSING = ({"error": "not_found"}, 404)
UNAVAILABLE = ({"error": "unavailable"}, 503)


def transfer(amount=1000, payer=THEO, recipient=BRIAN):
    """Only these three fields come from a create body."""
    return {"amount_cents": amount, "payer_id": payer, "recipient_id": recipient}


def dinner(group_id=DINNER):
    """Brian paid for pizza and Mihir paid for the cab. Each bill split evenly."""
    expenses = [
        {
            "id": f"{number:024x}",
            "group_id": group_id,
            "description": name,
            "payer_id": payer,
            "amount_cents": total,
            "allocations": [
                {"user_id": uid, "amount_cents": total // 3} for uid in MEMBERS
            ],
        }
        for number, name, payer, total in [
            (7, "Pizza", BRIAN, 6000),
            (8, "Cab", MIHIR, 3000),
        ]
    ]
    return GroupSnapshot(group_id, 0, set(MEMBERS), expenses, {}, {})


class SnapshotStore:
    """Test-only versioned snapshots. The lock covers the entire conditional write."""

    def __init__(self, *groups):
        self.groups = {group.group_id: group for group in groups}
        self.lock = Lock()
        self.attempts = []

    def read(self, group_id):
        """Each caller sees its own consistent copy."""
        with self.lock:
            return deepcopy(self.groups.get(group_id))

    def save_if_current(self, snapshot, payment, request):
        """Check the version and save the payment and retry key together."""
        with self.lock:
            self.attempts.append(snapshot.version)
            current = self.groups[snapshot.group_id]
            if current.version != snapshot.version:
                return False
            requests = current.requests.copy()
            if request:
                requests[request] = payment["id"]
            self.groups[snapshot.group_id] = replace(
                current,
                version=current.version + 1,
                repayments={**current.repayments, payment["id"]: payment.copy()},
                requests=requests,
            )
            return True


@pytest.fixture(name="store")
def dinner_store():
    """Start with $30 outstanding and no payments."""
    return SnapshotStore(dinner())


def check_dinner(store, owed, original):
    """Spending and both individual bills must survive each transition."""
    assert Repayments(store, DINNER, MIHIR).balances() == (
        [
            {"user_id": uid, "balance_cents": cents}
            for uid, cents in zip(MEMBERS, [owed, 0, -owed], strict=True)
        ],
        200,
    )
    saved = store.read(DINNER).expenses
    assert saved == original
    assert sum(bill["amount_cents"] for bill in saved) == 9000


def test_dinner_settlement(store):
    """A $10 partial payment and the last $20 settle once, including replays."""
    sender = Repayments(store, DINNER, THEO)
    recipient = Repayments(store, DINNER, BRIAN)
    original = store.read(DINNER).expenses
    key = str(uuid4())
    check_dinner(store, 3000, original)
    pending = dict(
        transfer(),
        id=PAYMENT,
        group_id=DINNER,
        created_at=SENT,
        confirmed_at=None,
        status="pending",
    )
    with patch("api.repayments.ObjectId", return_value=PAYMENT), patch(
        "api.repayments._now", return_value=SENT
    ):
        assert sender.create(transfer(), key) == (pending, 201)
    assert sender.create(transfer(), key) == (pending, 200)
    assert recipient.history() == ([pending], 200)
    assert store.read(DINNER).available_cents(THEO, BRIAN) == 2000
    assert sender.create(transfer(2001), str(uuid4())) == OVERPAYMENT
    check_dinner(store, 3000, original)

    confirmed = dict(pending, confirmed_at=RECEIVED, status="confirmed")
    with patch("api.repayments._now", return_value=RECEIVED):
        assert recipient.confirm(PAYMENT) == (confirmed, 200)
    assert sender.create(transfer(), key) == (confirmed, 200)
    check_dinner(store, 2000, original)
    last, status = sender.create(transfer(2000), str(uuid4()))
    assert status == 201
    check_dinner(store, 2000, original)
    result, status = recipient.confirm(last["id"])
    assert status == 200 and result["status"] == "confirmed"
    check_dinner(store, 0, original)
    assert recipient.confirm(last["id"]) == (result, 200)
    assert recipient.confirm(PAYMENT) == (confirmed, 200)
    assert sender.history() == ([confirmed, result], 200)
    assert sender.create(transfer(1), str(uuid4())) == OVERPAYMENT
    assert store.read(DINNER).version == 4
    check_dinner(store, 0, original)


@pytest.mark.parametrize("amount", [True, False, 0, -1, 1.0, "100", None, []])
def test_invalid_amount(store, amount):
    """JSON booleans, floats and coercible strings are not integer cents."""
    result = Repayments(store, DINNER, THEO).create(transfer(amount), str(uuid4()))
    assert result == ({"error": "invalid_amount"}, 400)
    assert not store.attempts


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", PAYMENT),
        ("group_id", OTHER),
        ("actor_id", BRIAN),
        ("user_id", BRIAN),
        ("member_ids", [OTHER]),
        ("status", "confirmed"),
        ("created_at", SENT),
        ("confirmed_at", RECEIVED),
        ("idempotency_key", str(uuid4())),
    ],
)
def test_server_fields(store, field, value):
    """Extra client fields cannot change identity, status, time or the retry key."""
    data = {**transfer(), field: value}
    assert Repayments(store, DINNER, THEO).create(data, str(uuid4())) == FORBIDDEN
    assert not store.attempts


@pytest.mark.parametrize("actor", [None, "", "invalid", [], 10**23])
def test_invalid_session(actor):
    """Reject invalid session results before accessing a group."""
    backend = Mock()
    service = Repayments(backend, DINNER, actor)
    error = ({"error": "invalid_session"}, 401)
    assert service.create(transfer(), str(uuid4())) == service.confirm(PAYMENT) == error
    assert service.balances() == service.history() == error
    backend.read.assert_not_called()


def test_actor_and_parties(store):
    """Require a current member on each side and a party as actor."""
    key = str(uuid4())
    sender = Repayments(store, DINNER, THEO)
    outsider = Repayments(store, DINNER, OTHER)
    assert outsider.history() == outsider.balances() == FORBIDDEN
    assert outsider.create(transfer(payer=OTHER), key) == FORBIDDEN
    assert Repayments(store, DINNER, MIHIR).create(transfer(), key) == FORBIDDEN
    assert sender.create(transfer(recipient=THEO), key) == (
        {"error": "self_payment"},
        400,
    )
    for uid in [OTHER, "bad", None, []]:
        assert sender.create(transfer(recipient=uid), key) == FORBIDDEN
        assert sender.create(transfer(payer=uid, recipient=THEO), key) == FORBIDDEN
    assert sender.create(transfer(payer=BRIAN, recipient=THEO), key) == OVERPAYMENT
    assert sender.create(transfer(recipient=MIHIR), key) == OVERPAYMENT
    assert sender.confirm(PAYMENT) == sender.confirm(None) == MISSING
    assert Repayments(store, OTHER, THEO).history() == MISSING
    assert not store.attempts


def test_only_saved_recipient(store):
    """Authorization also applies to already confirmed records."""
    sender = Repayments(store, DINNER, THEO)
    pending, _ = sender.create(transfer(), str(uuid4()))
    for _ in range(2):
        for actor in [THEO, MIHIR, OTHER]:
            assert Repayments(store, DINNER, actor).confirm(pending["id"]) == FORBIDDEN
        assert Repayments(store, DINNER, BRIAN).confirm(pending["id"])[1] == 200
    assert len(store.attempts) == 2


def test_direct_receipt(store):
    """The recipient can record distinct equal receipts with fresh keys."""
    recipient = Repayments(store, DINNER, BRIAN)
    key = str(uuid4())
    first, status = recipient.create(transfer(), key)
    assert status == 201 and first["status"] == "confirmed"
    assert first["created_at"] == first["confirmed_at"]
    assert first["created_at"].endswith("Z")
    assert datetime.fromisoformat(first["created_at"]).utcoffset().total_seconds() == 0
    assert is_user_id(first["id"])
    assert recipient.create(transfer(), key) == (first, 200)
    second, status = recipient.create(transfer(), str(uuid4()))
    assert status == 201 and first["id"] != second["id"]
    assert recipient.history() == ([first, second], 200)
    assert recipient.create(transfer(1001), str(uuid4())) == OVERPAYMENT
    check_dinner(store, 1000, dinner().expenses)


def test_matching_receipt_requires_explicit_confirmation(store):
    """A separate $10 receipt cannot silently confirm a pending $10 send."""
    key = str(uuid4())
    sender = Repayments(store, DINNER, THEO)
    recipient = Repayments(store, DINNER, BRIAN)
    pending, _ = sender.create(transfer(), key)
    before = store.read(DINNER)
    assert recipient.create(transfer(), str(uuid4())) == CONFLICT
    assert recipient.create(transfer(), key) == CONFLICT  # Different actor.
    assert store.read(DINNER) == before
    assert store.attempts == [0]
    assert sender.create(transfer(), key) == (pending, 200)
    confirmed, status = recipient.confirm(pending["id"])
    assert status == 200 and confirmed["status"] == "confirmed"
    assert confirmed["id"] == pending["id"]
    assert confirmed["created_at"] == pending["created_at"]
    separate, status = recipient.create(transfer(), str(uuid4()))
    assert status == 201 and separate["id"] != confirmed["id"]
    assert sender.history() == ([confirmed, separate], 200)
    check_dinner(store, 1000, dinner().expenses)


def test_receipt_replay_precedes_new_pending_match(store):
    """An existing receipt UUID identifies its own record despite a later send."""
    recipient = Repayments(store, DINNER, BRIAN)
    key = str(uuid4())
    receipt, _ = recipient.create(transfer(), key)
    pending, _ = Repayments(store, DINNER, THEO).create(transfer(), str(uuid4()))
    assert recipient.create(transfer(), key) == (receipt, 200)
    assert recipient.create(transfer(), str(uuid4())) == CONFLICT
    assert recipient.history() == ([receipt, pending], 200)
    assert store.attempts == [0, 1]


def test_ambiguous_receipt(store):
    """Two equal pending sends require the recipient to pick an ID."""
    sender = Repayments(store, DINNER, THEO)
    recipient = Repayments(store, DINNER, BRIAN)
    first, _ = sender.create(transfer(), str(uuid4()))
    second, _ = sender.create(transfer(), str(uuid4()))
    assert first["id"] != second["id"]
    assert recipient.create(transfer(), str(uuid4())) == CONFLICT
    assert recipient.history() == ([first, second], 200)
    for row in (second, first):
        assert recipient.create(transfer(), str(uuid4())) == CONFLICT
        assert recipient.confirm(row["id"])[1] == 200
    check_dinner(store, 1000, dinner().expenses)


def test_request_and_payment_id_conflicts(store):
    """Changing payload on retry or colliding with a saved ID cannot overwrite it."""
    sender = Repayments(store, DINNER, THEO)
    key = str(uuid4())
    for invalid in (None, "bad", 4, []):
        assert sender.create(transfer(), invalid) == CONFLICT
    first, _ = sender.create(transfer(), key)
    assert sender.create(transfer(999), key) == CONFLICT
    assert sender.create(transfer(recipient=MIHIR), key) == CONFLICT
    with patch("api.repayments.ObjectId", return_value=first["id"]):
        assert sender.create(transfer(), str(uuid4())) == CONFLICT
    assert sender.history() == ([first], 200)
    assert store.attempts == [0]


def test_group_scope():
    """One actor's key in two groups is independent, as are departure checks."""
    store = SnapshotStore(dinner(), dinner(OTHER))
    key = str(uuid4())
    first, _ = Repayments(store, DINNER, THEO).create(transfer(), key)
    second, status = Repayments(store, OTHER, THEO).create(transfer(3000), key)
    assert status == 201 and second["group_id"] == OTHER
    recipient = Repayments(store, DINNER, BRIAN)
    assert recipient.confirm(second["id"]) == MISSING
    assert recipient.history() == ([first], 200)
    assert has_pending(DINNER, THEO, [first])
    assert has_pending(DINNER, BRIAN, [first])
    assert not has_pending(DINNER, MIHIR, [first])
    confirmed, _ = recipient.confirm(first["id"])
    assert not has_pending(DINNER, THEO, [confirmed, second])
    assert not has_pending(DINNER, BRIAN, [confirmed, second])


def bill(payer, debtor, amount):
    """A bill for one other member changes both net amounts."""
    return {
        "group_id": DINNER,
        "payer_id": payer,
        "amount_cents": amount,
        "allocations": [{"user_id": debtor, "amount_cents": amount}],
    }


def test_departure_net_and_settlement(store):
    """Credit and debt both prevent departure even without a pending transfer."""
    group = store.read(DINNER)
    for uid, cents in [(BRIAN, 3000), (THEO, -3000), (MIHIR, 0)]:
        status = departure_status(group, uid)
        assert status == (cents, False)
        assert status.can_leave is (cents == 0)

    receipt, status_code = Repayments(store, DINNER, BRIAN).create(
        transfer(3000), str(uuid4())
    )
    assert status_code == 201 and receipt["status"] == "confirmed"
    settled = store.read(DINNER)
    assert departure_status(settled, ObjectId(THEO)).can_leave
    assert departure_status(settled, BRIAN).can_leave


def test_departure_pending_at_zero(store):
    """An offsetting bill clears the net but leaves the pending send unresolved."""
    pending, status = Repayments(store, DINNER, THEO).create(transfer(), str(uuid4()))
    assert status == 201
    group = store.read(DINNER)
    group.expenses.append(bill(THEO, BRIAN, 3000))
    for uid in (THEO, BRIAN):
        result = departure_status(group, uid)
        assert result == (0, True)
        assert not result.can_leave
    assert departure_status(group, MIHIR).can_leave
    group.repayments[pending["id"]]["amount_cents"] = -1
    with pytest.raises(ValueError, match="invalid_snapshot"):
        departure_status(group, THEO)


@pytest.mark.parametrize("uid", [OTHER, None])
def test_departure_requires_current_member(uid):
    """An absent or malformed user must never default to a zero balance."""
    with pytest.raises(ValueError):
        departure_status(dinner(), uid)


@pytest.mark.parametrize(
    "group_id,data",
    [
        (OTHER, transfer()),
        (DINNER, transfer(999)),
        (DINNER, transfer(payer=MIHIR)),
        (DINNER, transfer(recipient=OTHER)),
    ],
)
def test_distinct_receipt_with_pending_send(group_id, data):
    """A different group, amount or party allows a separate receipt within limits."""
    group = dinner()
    group.member_ids.add(OTHER)
    group.expenses.append(bill(OTHER, MIHIR, 3000))
    store = SnapshotStore(group, dinner(OTHER))
    pending, _ = Repayments(store, DINNER, THEO).create(transfer(), str(uuid4()))
    recipient = Repayments(store, group_id, data["recipient_id"])
    receipt, status = recipient.create(data, str(uuid4()))
    assert status == 201 and receipt["status"] == "confirmed"
    assert store.read(DINNER).repayments[pending["id"]] == pending


@pytest.mark.parametrize("change", ["expense", "other_pending", THEO, BRIAN])
def test_recheck_on_confirmation(store, change):
    """Keep other reservations and recheck the latest expenses and membership."""
    sender = Repayments(store, DINNER, THEO)
    recipient = Repayments(store, DINNER, BRIAN)
    pending, _ = sender.create(transfer(2000), str(uuid4()))
    if change == "other_pending":
        sender.create(transfer(), str(uuid4()))
    snapshot = store.read(DINNER)
    if change in MEMBERS:
        snapshot.member_ids.remove(change)
        expected = FORBIDDEN
    else:
        decrease = 1000 if change == "other_pending" else 1001
        snapshot.expenses.append(bill(THEO, BRIAN, decrease))
        expected = OVERPAYMENT
    store.groups[DINNER] = replace(snapshot, version=snapshot.version + 1)
    assert recipient.confirm(pending["id"]) == expected
    assert recipient.create(transfer(2000), str(uuid4())) == (
        FORBIDDEN if change in MEMBERS else CONFLICT
    )
    assert store.read(DINNER).repayments == snapshot.repayments


def race(store, first, second):
    """Force both threads to finish validation on the same version before saving."""
    version = store.read(DINNER).version
    start = len(store.attempts)
    barrier = Barrier(2, timeout=5)
    commit = store.save_if_current

    def synchronized(snapshot, payment, request):
        if snapshot.version == version:
            barrier.wait()
        return commit(snapshot, payment, request)

    with patch.object(store, "save_if_current", synchronized), ThreadPoolExecutor(
        max_workers=2
    ) as pool:
        futures = [pool.submit(operation) for operation in (first, second)]
        results = [future.result() for future in futures]
    assert store.attempts[start : start + 2] == [version, version]
    return results


@pytest.mark.parametrize(
    "second",
    [transfer(2000), transfer(2000, payer=MIHIR), transfer(2000, recipient=OTHER)],
    ids=["same-pair", "shared-recipient", "shared-payer"],
)
def test_concurrent_reservations(second):
    """Two $20 submissions cannot both claim the same $30 on either side."""
    group = dinner()
    if second != transfer(2000):
        group.member_ids.add(OTHER)
        group.expenses.append(bill(OTHER, MIHIR, 3000))
    store = SnapshotStore(group)
    results = race(
        store,
        lambda: Repayments(store, DINNER, THEO).create(transfer(2000), str(uuid4())),
        lambda: Repayments(store, DINNER, second["payer_id"]).create(
            second, str(uuid4())
        ),
    )
    assert OVERPAYMENT in results
    saved = store.read(DINNER)
    assert saved.version == len(saved.requests) == len(saved.repayments) == 1
    winner = next(iter(saved.repayments.values()))
    assert (winner, 201) in results
    assert winner["amount_cents"] == 2000 and winner["status"] == "pending"
    assert saved.balances() == group.balances()
    assert saved.available_cents(THEO, BRIAN) == 1000
    assert saved.available_cents(second["payer_id"], second["recipient_id"]) == 1000


def test_concurrent_equal_sends_with_room(store):
    """A stale version can still commit after rechecking the remaining $20."""
    sender = Repayments(store, DINNER, THEO)

    def send():
        return sender.create(transfer(), str(uuid4()))

    first, second = race(store, send, send)
    assert first[1] == second[1] == 201 and first[0]["id"] != second[0]["id"]
    assert store.attempts == [0, 0, 1]
    assert store.read(DINNER).available_cents(THEO, BRIAN) == 1000


def test_concurrent_confirmation(store):
    """Two recipient confirmations return one timestamp and one balance change."""
    pending, _ = Repayments(store, DINNER, THEO).create(transfer(), str(uuid4()))
    recipient = Repayments(store, DINNER, BRIAN)

    def confirm():
        return recipient.confirm(pending["id"])

    first, second = race(store, confirm, confirm)
    assert first == second
    confirmed, status = first
    assert status == 200 and confirmed["confirmed_at"]
    assert recipient.history() == ([confirmed], 200)
    assert store.read(DINNER).version == 2
    check_dinner(store, 2000, dinner().expenses)


@pytest.mark.parametrize("amount", [1000, 1001])
def test_concurrent_key_use(store, amount):
    """The winner saves the key and transfer in the same conditional write."""
    sender = Repayments(store, DINNER, THEO)
    key = str(uuid4())
    results = race(
        store,
        lambda: sender.create(transfer(), key),
        lambda: sender.create(transfer(amount), key),
    )
    rows, _ = sender.history()
    assert len(rows) == 1 and (rows[0], 201) in results
    assert store.read(DINNER).version == 1
    expected = (rows[0], 200) if amount == 1000 else CONFLICT
    assert expected in results


def test_receipt_rechecks_for_new_pending_match(store):
    """A matching send arriving before the conditional write defeats the receipt."""
    sender = Repayments(store, DINNER, THEO)
    delayed = Mock(wraps=store)

    def send_first(*args):
        assert sender.create(transfer(), str(uuid4()))[1] == 201
        return store.save_if_current(*args)

    delayed.save_if_current.side_effect = send_first
    assert (
        Repayments(delayed, DINNER, BRIAN).create(transfer(), str(uuid4())) == CONFLICT
    )
    delayed.save_if_current.assert_called_once()
    rows, _ = sender.history()
    assert len(rows) == 1 and rows[0]["status"] == "pending"
    check_dinner(store, 3000, dinner().expenses)


@pytest.mark.parametrize("timeout", [True, False])
@pytest.mark.parametrize("actor", [THEO, BRIAN])
def test_lost_response(store, timeout, actor):
    """Reload after a committed write that never returned an acknowledgment."""
    backend = Mock(wraps=store)

    def lose_reply(*args):
        assert store.save_if_current(*args)
        if timeout:
            raise TimeoutError

    backend.save_if_current.side_effect = lose_reply
    service = Repayments(backend, DINNER, actor)
    assert service.create(transfer(), str(uuid4())) == UNAVAILABLE
    backend.save_if_current.assert_called_once()
    backend.read.assert_called_once_with(DINNER)
    rows, status = service.history()
    assert status == 200 and len(rows) == 1
    assert rows[0]["status"] == ("pending" if actor == THEO else "confirmed")


def test_unavailable_history(store):
    """Do not write after a failed read."""
    backend = Mock(wraps=store)
    backend.read.side_effect = TimeoutError
    sender = Repayments(backend, DINNER, THEO)
    assert sender.history() == sender.create(transfer(), str(uuid4())) == UNAVAILABLE
    backend.save_if_current.assert_not_called()


@pytest.mark.parametrize(
    "change",
    [
        {"group_id": OTHER},
        {"id": OTHER},
        {"status": "unknown"},
        {"status": "confirmed"},
        {"confirmed_at": RECEIVED},
        {"payer_id": "invalid"},
        {"recipient_id": THEO},
        {"actor_id": THEO},
    ],
)
def test_invalid_snapshot(store, change):
    """Reject inconsistent history before disclosing it or reserving more money."""
    pending, _ = Repayments(store, DINNER, THEO).create(transfer(), str(uuid4()))
    store.groups[DINNER].repayments[pending["id"]].update(change)
    recipient = Repayments(store, DINNER, BRIAN)
    assert recipient.history() == recipient.confirm(pending["id"]) == UNAVAILABLE
    assert recipient.create(transfer(1), str(uuid4())) == UNAVAILABLE
    assert store.attempts == [0]


@pytest.mark.parametrize("amount", [-1000, 0, True, 10.5, None, "500"])
def test_corrupt_reservation_never_increases_limit(store, amount):
    """Even a caller calculating the limit directly must reject corrupt cents."""
    sender = Repayments(store, DINNER, THEO)
    pending, _ = sender.create(transfer(), str(uuid4()))
    group = store.groups[DINNER]
    group.repayments[pending["id"]]["amount_cents"] = amount
    assert sender.create(transfer(3001), str(uuid4())) == UNAVAILABLE
    assert sender.create(transfer(1), str(uuid4())) == UNAVAILABLE
    assert Repayments(store, DINNER, BRIAN).confirm(pending["id"]) == UNAVAILABLE
    with pytest.raises(ValueError):
        group.available_cents(THEO, BRIAN)
    assert store.attempts == [0]


@pytest.mark.parametrize("bad_id", [None, "", "x" * 24, 10**23])
def test_invalid_matching_storage_id(store, bad_id):
    """Even a matching index and row ID must be canonical."""
    sender = Repayments(store, DINNER, THEO)
    pending, _ = sender.create(transfer(), str(uuid4()))
    saved = dict(pending, id=bad_id)
    store.groups[DINNER] = replace(dinner(), repayments={bad_id: saved})
    assert sender.history() == sender.create(transfer(1), str(uuid4())) == UNAVAILABLE
    assert store.attempts == [0]


@pytest.mark.parametrize("actor", [MIHIR, BRIAN])
def test_corrupt_request_owner(store, actor):
    """Only the sender can own the original request for a pending payment."""
    key = str(uuid4())
    sender = Repayments(store, DINNER, THEO)
    pending, _ = sender.create(transfer(), key)
    saved = store.groups[DINNER]
    store.groups[DINNER] = replace(saved, requests={(actor, key): pending["id"]})
    assert sender.create(transfer(), key) == UNAVAILABLE
    assert store.attempts == [0]


@pytest.mark.parametrize(
    "change",
    [
        {"group_id": OTHER},
        {"version": True},
        {"member_ids": None},
        {"member_ids": {*MEMBERS, "invalid"}},
        {"repayments": {PAYMENT: None}},
        {"requests": None},
        {"requests": {(THEO, str(uuid4())): PAYMENT}},
        {"expenses": None},
        {"expenses": [None]},
        {"expenses": [{"group_id": DINNER}]},
        {"expenses": [dict(bill(BRIAN, THEO, 3000), group_id=OTHER)]},
        {"expenses": [dict(bill(BRIAN, THEO, 3000), amount_cents=3001)]},
        {"expenses": [bill(BRIAN, "invalid", 3000)]},
        {
            "expenses": [
                dict(
                    bill(BRIAN, THEO, 3000),
                    allocations=bill(BRIAN, THEO, 1500)["allocations"] * 2,
                )
            ]
        },
    ],
)
def test_corrupt_group(store, change):
    """A bad group snapshot is an outage, even if a valid bill covers the amount."""
    group = dinner()
    if change.get("expenses"):
        change = {"expenses": group.expenses + change["expenses"]}
    store.groups[DINNER] = replace(group, **change)
    sender = Repayments(store, DINNER, THEO)
    assert sender.balances() == sender.history() == UNAVAILABLE
    assert sender.create(transfer(1), str(uuid4())) == UNAVAILABLE
    assert not store.attempts


def test_competing_payment_becomes_visible_after_aborts(store):
    """Reload after a short conflict burst and honor the newly reserved amount."""
    backend = Mock(wraps=store)
    sender = Repayments(backend, DINNER, THEO)

    def competing_write(*_args):
        if backend.save_if_current.call_count == 3:
            assert (
                Repayments(store, DINNER, THEO).create(transfer(2000), str(uuid4()))[1]
                == 201
            )
        return False

    backend.save_if_current.side_effect = competing_write
    with patch("api.repayments.sleep") as pause:
        assert sender.create(transfer(2000), str(uuid4())) == OVERPAYMENT
    assert pause.call_count == 3 and backend.read.call_count == 4
    assert store.attempts == [0]


def test_conflict_retries_are_bounded(store):
    """Return unavailable if the group stays busy without ever accepting a write."""
    backend = Mock(wraps=store)
    backend.save_if_current.return_value = False
    with patch("api.repayments.sleep") as pause:
        assert (
            Repayments(backend, DINNER, THEO).create(transfer(), str(uuid4()))
            == UNAVAILABLE
        )
    assert backend.save_if_current.call_count == 5
    assert pause.call_count == 4 and not store.attempts
