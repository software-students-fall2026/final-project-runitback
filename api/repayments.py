"""Repayment rules using authenticated IDs and group snapshots.

The caller resolves the group from the path or saved repayment. A store reads
one consistent snapshot per group. save_if_current(snapshot, payment, request)
must check the version and atomically save the payment and optional request
mapping, advancing the version. Membership and expense changes must advance it
too. Only False guarantees a stale version with no write. An unknown outcome
or OSError requires reloading history.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from time import sleep
from typing import NamedTuple
from uuid import UUID

from bson import ObjectId

from api.balances import calculate_balances
from api.splits import is_user_id

TRANSFER = {"payer_id", "recipient_id", "amount_cents"}
PAYMENT_FIELDS = TRANSFER | {"id", "group_id", "status", "created_at", "confirmed_at"}


@dataclass(frozen=True)
class GroupSnapshot:
    """Server data in public ID format. Adapters should load only active bills."""

    group_id: str
    version: int
    member_ids: set[str]
    expenses: list[dict]
    repayments: dict[str, dict]
    requests: dict[tuple[str, str], str]  # (actor, UUID) -> repayment ID

    def balances(self):
        """Check reservations too, since the calculator skips pending payments."""
        _check_snapshot(self)
        return calculate_balances(
            self.group_id,
            self.member_ids,
            _active_expenses(self),
            self.repayments.values(),
        )

    def available_cents(self, payer, recipient, confirming=None):
        """Reserve across counterparties, excluding only the transfer being confirmed."""
        return _remaining(self, self.balances(), payer, recipient, confirming)


def _remaining(group, balances, payer, recipient, confirming):
    net = {row["user_id"]: row["balance_cents"] for row in balances}
    outgoing, incoming = -net[payer], net[recipient]
    for payment in group.repayments.values():
        if payment["status"] != "pending" or payment["id"] == confirming:
            continue
        if payment["payer_id"] == payer:
            outgoing -= payment["amount_cents"]
        if payment["recipient_id"] == recipient:
            incoming -= payment["amount_cents"]
    return max(0, min(outgoing, incoming))


def has_pending(group_id, user_id, repayments):
    """Check both directions for a group departure or removal."""
    return any(
        payment["group_id"] == group_id
        and payment["status"] == "pending"
        and user_id in (payment["payer_id"], payment["recipient_id"])
        for payment in repayments
    )


class DepartureStatus(NamedTuple):
    """Financial checks only. The group owner still controls removal."""

    net_cents: int
    pending: bool

    @property
    def can_leave(self):
        """Either a nonzero balance or an unresolved transfer blocks departure."""
        return self.net_cents == 0 and not self.pending


def departure_status(snapshot, user_id):
    """Use one snapshot. A later removal must still check its version."""
    if isinstance(user_id, ObjectId):
        user_id = str(user_id)
    if not isinstance(snapshot, GroupSnapshot) or not is_user_id(user_id):
        raise ValueError("invalid_departure")
    try:
        net = {row["user_id"]: row["balance_cents"] for row in snapshot.balances()}
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("invalid_snapshot") from exc
    if user_id not in snapshot.member_ids:
        raise ValueError("not_member")
    pending = has_pending(snapshot.group_id, user_id, snapshot.repayments.values())
    return DepartureStatus(net[user_id], pending)


def _now():
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _error(code, status):
    return {"error": code}, status


def _valid_key(key):
    if not isinstance(key, str):
        return False
    try:
        return str(UUID(key)) == key
    except ValueError:
        return False


def _positive_cents(amount):
    return isinstance(amount, int) and not isinstance(amount, bool) and amount > 0


def _valid_payment(group_id, payment_id, row):
    """The mapping key and saved public ID must identify the same valid payment."""
    if not isinstance(row, dict) or row.keys() != PAYMENT_FIELDS:
        return False
    if row["status"] == "pending":
        valid_status = row["confirmed_at"] is None
    else:
        valid_status = row["status"] == "confirmed" and _utc_time(row["confirmed_at"])
    return (
        valid_status
        and _utc_time(row["created_at"])
        and row["group_id"] == group_id
        and is_user_id(payment_id)
        and row["id"] == payment_id
        and is_user_id(row["payer_id"])
        and is_user_id(row["recipient_id"])
        and row["payer_id"] != row["recipient_id"]
        and _positive_cents(row["amount_cents"])
    )


def _utc_time(value):
    return (
        isinstance(value, str)
        and value.endswith("Z")
        and datetime.fromisoformat(value).tzinfo == timezone.utc
    )


def _check_snapshot(group):
    """Reject broken references before returning history or calculating a limit."""
    if (
        not isinstance(group.version, int)
        or isinstance(group.version, bool)
        or group.version < 0
    ):
        raise ValueError("invalid_version")
    if not (
        is_user_id(group.group_id)
        and isinstance(group.member_ids, set)
        and group.member_ids
        and all(is_user_id(uid) for uid in group.member_ids)
    ):
        raise ValueError("invalid_group")
    if not isinstance(group.repayments, dict) or not all(
        _valid_payment(group.group_id, pid, row)
        for pid, row in group.repayments.items()
    ):
        raise ValueError("invalid_repayment")
    if not isinstance(group.requests, dict):
        raise ValueError("invalid_requests")
    for (actor, key), payment_id in group.requests.items():
        row = group.repayments[payment_id]
        if not _valid_key(key) or actor not in (row["payer_id"], row["recipient_id"]):
            raise ValueError("invalid_request")
        if actor == row["recipient_id"] and row["status"] == "pending":
            raise ValueError("invalid_receipt")


def _active_expenses(group):
    """Skip deletion markers before reading allocations, even on mixed snapshots."""
    if not isinstance(group.expenses, list):
        raise ValueError("invalid_expenses")
    for bill in group.expenses:
        if not isinstance(bill, dict) or str(bill["group_id"]) != group.group_id:
            raise ValueError("invalid_expense_group")
        if bill.get("deleted") is True:
            continue
        parties = [share["user_id"] for share in bill["allocations"]]
        if (
            not is_user_id(bill["payer_id"])
            or not all(map(is_user_id, parties))
            or len(set(parties)) != len(parties)
        ):
            raise ValueError("invalid_expense_party")
        yield bill


def _validate(data, actor, members):
    if not isinstance(data, dict) or data.keys() - TRANSFER:
        return _error("forbidden", 403)
    if not _positive_cents(data.get("amount_cents")):
        return _error("invalid_amount", 400)
    parties = data.get("payer_id"), data.get("recipient_id")
    if actor not in parties or not all(
        is_user_id(uid) and uid in members for uid in parties
    ):
        return _error("forbidden", 403)
    if parties[0] == parties[1]:
        return _error("self_payment", 400)
    return None


def _transfer(payment):
    return {field: payment[field] for field in TRANSFER}


def _submission(group, request, data):
    """Replay a saved key first. A matching pending send needs review by ID."""
    actor, key = request
    error = _validate(data, actor, group.member_ids)
    if error:
        return None, error
    if not _valid_key(key):
        return None, _error("request_conflict", 409)
    if request in group.requests:
        prior = group.repayments[group.requests[request]]
        if _transfer(prior) != data:
            return None, _error("request_conflict", 409)
        return None, (prior.copy(), 200)
    if actor == data["recipient_id"] and any(
        row["status"] == "pending" and _transfer(row) == data
        for row in group.repayments.values()
    ):
        return None, _error("request_conflict", 409)
    return _new_payment(group, data, actor)


def _confirmation(group, actor, payment_id):
    """Confirm only the saved payment explicitly selected by the recipient."""
    if not is_user_id(payment_id) or payment_id not in group.repayments:
        return None, _error("not_found", 404)
    saved = group.repayments[payment_id]
    if actor != saved["recipient_id"] or saved["payer_id"] not in group.member_ids:
        return None, _error("forbidden", 403)
    if saved["status"] == "confirmed":
        return None, (saved.copy(), 200)
    return dict(saved, status="confirmed", confirmed_at=_now()), None


def _new_payment(group, data, actor):
    payment_id = str(ObjectId())
    if payment_id in group.repayments:
        return None, _error("request_conflict", 409)
    received = actor == data["recipient_id"]
    now = _now()
    payment = {
        **data,
        "id": payment_id,
        "group_id": group.group_id,
        "status": "confirmed" if received else "pending",
        "created_at": now,
        "confirmed_at": now if received else None,
    }
    return payment, None


class Repayments:
    """Group operations for one server-validated session, returning (body, status)."""

    def __init__(self, store, group_id, actor_id):
        self.store = store
        self.group_id = group_id
        self.actor = actor_id

    def _read(self):
        if not is_user_id(self.actor):
            return None, None, _error("invalid_session", 401)
        try:
            group = (
                self.store.read(self.group_id) if is_user_id(self.group_id) else None
            )
            if group is None:
                return None, None, _error("not_found", 404)
            if not isinstance(group, GroupSnapshot) or group.group_id != self.group_id:
                return None, None, _error("unavailable", 503)
            balances = group.balances()
        except (OSError, KeyError, TypeError, ValueError):
            return None, None, _error("unavailable", 503)
        if self.actor not in group.member_ids:
            return None, None, _error("forbidden", 403)
        return group, balances, None

    def balances(self):
        """Return the saved bills and confirmations as net cents per user."""
        _, balances, error = self._read()
        return error or (balances, 200)

    def history(self):
        """Return payment fields without the private request keys."""
        group, _, error = self._read()
        return error or ([row.copy() for row in group.repayments.values()], 200)

    def create(self, data, key):
        """Reserve a send or record a receipt with a proposed Idempotency-Key."""
        return self._write(data, (self.actor, key), None)

    def confirm(self, payment_id):
        """Only the saved recipient can confirm or replay a confirmation."""
        return self._write(None, None, payment_id)

    def _write(self, data, request, payment_id):
        # A competing write can still be committing when MongoDB aborts ours.
        # Only a definite False below may retry. Recheck the whole group each time.
        for delay in (0, 0.01, 0.03, 0.09, 0.18):
            if delay:
                sleep(delay)
            group, balances, error = self._read()
            if error:
                return error
            if request:
                payment, response = _submission(group, request, data)
                status = 201
            else:
                payment, response = _confirmation(group, self.actor, payment_id)
                status = 200
            if response:
                return response

            limit = _remaining(
                group,
                balances,
                payment["payer_id"],
                payment["recipient_id"],
                payment_id,
            )
            if payment["amount_cents"] > limit:
                return _error("overpayment", 409)
            try:
                written = self.store.save_if_current(group, payment, request)
            except OSError:
                break
            if written is True:
                return payment.copy(), status
            if written is not False:
                break
        return _error("unavailable", 503)
