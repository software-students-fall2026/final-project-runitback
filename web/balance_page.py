"""Balances for a server-supplied group and an injected, authenticated API."""

from datetime import datetime
import re
from uuid import uuid4

from flask import redirect, render_template, request, session
from requests import RequestException

from web.balance_client import valid_id

ERRORS = {
    "invalid_amount": "Enter a positive dollar amount with up to two decimal places.",
    "self_payment": "Choose another group member.",
    "invalid_session": "Sign in again to see your balances.",
    "forbidden": "You don’t have access to these balances or this payment.",
    "not_found": "This group or payment is no longer available.",
    "overpayment": "The amount available has changed. Check the latest balances.",
    "request_conflict": "This review is out of date. Check your repayment history.",
    "unavailable": "We couldn’t load balances and repayment history. Please reload.",
    "uncertain": (
        "We couldn’t tell if this was saved. Reload history and check before recording again."
    ),
}


class PageError(Exception):
    """A failed read or submission, optionally with an ambiguous receipt."""

    def __init__(self, status, code, conflict=None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.conflict = conflict
        self.message = ERRORS.get(code, ERRORS["unavailable"])


def dollars(cents):
    """Format the magnitude of a signed balance without floating point."""
    whole, fraction = divmod(abs(cents), 100)
    return f"${whole:,}.{fraction:02d}"


def _call(api, method, path, **options):
    """The injected adapter returns (status, JSON). Never retry a write."""
    try:
        status, body = api(method, path, **options)
    except RequestException:
        status, body = 503, None
    if (
        status in (400, 401, 403, 404, 409)
        and isinstance(body, dict)
        and isinstance(body.get("error"), str)
    ):
        raise PageError(status, body.get("error"))
    if method == "GET":
        if status == 200 and isinstance(body, list):
            return body
        raise PageError(503, "unavailable")
    if status not in (200, 201) or not isinstance(body, dict):
        raise PageError(503, "uncertain")
    return body


def _time(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError
    return datetime.fromisoformat(value)


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _checked_payment(row, group_id):
    if not all(valid_id(row[k]) for k in ("id", "payer_id", "recipient_id")):
        raise ValueError
    if (
        row["group_id"] != group_id
        or row["payer_id"] == row["recipient_id"]
        or not _integer(row["amount_cents"])
        or row["amount_cents"] <= 0
    ):
        raise ValueError
    created = _time(row["created_at"])
    if row["status"] == "pending" and row["confirmed_at"] is None:
        return created
    if row["status"] == "confirmed":
        return _time(row["confirmed_at"])
    raise ValueError


def _history(rows, group_id):
    """Do not display another group’s history or reserve an invalid row."""
    history = []
    seen = set()
    for row in rows:
        when = _checked_payment(row, group_id)
        if row["id"] in seen:
            raise ValueError
        seen.add(row["id"])
        history.append({**row, "when": when})
    return sorted(history, key=lambda row: row["when"], reverse=True)


def _limits(net, history, exclude=None):
    """Reserve every pending transfer, except the one being confirmed."""
    outgoing = {uid: -amount for uid, amount in net.items()}
    incoming = net.copy()
    for row in history:
        if row["status"] == "pending" and row["id"] != exclude:
            outgoing[row["payer_id"]] -= row["amount_cents"]
            incoming[row["recipient_id"]] -= row["amount_cents"]
    return outgoing, incoming


def _load(group, api):
    actor = group["user_id"]
    if actor not in group["member_ids"]:
        raise PageError(403, "forbidden")
    base = f"/api/groups/{group['id']}"
    rows = _call(api, "GET", base + "/balances")
    payments = _call(api, "GET", base + "/repayments")
    try:
        net = {row["user_id"]: row["balance_cents"] for row in rows}
        if len(net) != len(rows) or not all(map(valid_id, net)):
            raise ValueError
        if not all(map(_integer, net.values())) or sum(net.values()) != 0:
            raise ValueError
        if (net or payments) and not set(group["member_ids"]).issubset(net):
            raise ValueError
        history = _history(payments, group["id"])
        outgoing, incoming = _limits(net, history)
    except (KeyError, TypeError, ValueError) as error:
        raise PageError(503, "unavailable") from error

    balance = net.get(actor, 0)
    own, others = (outgoing, incoming) if balance < 0 else (incoming, outgoing)
    choices = {
        uid: min(own[actor], others[uid])
        for uid in group["member_ids"]
        if uid != actor and balance and own[actor] > 0 and others[uid] > 0
    }
    return {
        "net": net,
        "history": history,
        "balance": balance,
        "available": min(max(0, own.get(actor, 0)), sum(choices.values())),
        "choices": choices,
        "pending": [
            row
            for row in history
            if row["status"] == "pending"
            and actor in (row["payer_id"], row["recipient_id"])
        ],
    }


def has_pending_receipt(history, group_id, actor, payment):
    """An equal incoming payment needs explicit review, never an inferred ID."""
    return actor == payment["recipient_id"] and any(
        row["status"] == "pending"
        and row["group_id"] == group_id
        and row["payer_id"] == payment["payer_id"]
        and row["recipient_id"] == actor
        and row["amount_cents"] == payment["amount_cents"]
        for row in history
    )


def _check_new_receipt(group, page, payment):
    if has_pending_receipt(page["history"], group["id"], group["user_id"], payment):
        raise PageError(409, "request_conflict", conflict=payment)


def _payment(group, page, member, amount):
    """Derive the direction from the signed balance, never from form IDs."""
    actor = group["user_id"]
    if member == actor:
        raise ValueError(ERRORS["self_payment"])
    if not re.fullmatch(r"[0-9]{1,17}(?:\.[0-9]{1,2})?", amount):
        raise ValueError(ERRORS["invalid_amount"])
    whole, _, fraction = amount.partition(".")
    cents = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if not cents:
        raise ValueError(ERRORS["invalid_amount"])
    payer, recipient = (actor, member) if page["balance"] < 0 else (member, actor)
    payment = {"payer_id": payer, "recipient_id": recipient, "amount_cents": cents}
    _check_new_receipt(group, page, payment)
    if not page["choices"]:
        raise PageError(409, "overpayment")
    if member not in page["choices"]:
        raise ValueError("Choose a member with an amount available to record.")
    limit = page["choices"][member]
    if cents > limit:
        raise ValueError(f"You can record up to {dollars(limit)} with this member.")
    return payment


def _receipt(group, page, payment_id):
    row = next((r for r in page["history"] if r["id"] == payment_id), None)
    if not row:
        raise PageError(404, "not_found")
    if row["recipient_id"] != group["user_id"]:
        raise PageError(403, "forbidden")
    if row["status"] != "pending":
        raise PageError(409, "request_conflict")
    return {k: row[k] for k in ("id", "payer_id", "recipient_id", "amount_cents")}


def _check_limit(page, payment):
    outgoing, incoming = _limits(page["net"], page["history"], payment.get("id"))
    maximum = min(outgoing[payment["payer_id"]], incoming[payment["recipient_id"]])
    if payment["amount_cents"] > maximum:
        raise PageError(409, "overpayment")


def _create(api, group, page, review):
    payment = review["payment"]
    if not {payment["payer_id"], payment["recipient_id"]}.issubset(group["member_ids"]):
        raise PageError(409, "request_conflict")
    _check_new_receipt(group, page, payment)
    _check_limit(page, payment)
    try:
        return _call(
            api,
            "POST",
            f"/api/groups/{group['id']}/repayments",
            json=payment,
            headers={"Idempotency-Key": review["key"]},
        )
    except PageError as error:
        # A pending send can arrive between the last read and the create.
        if (
            error.code == "request_conflict"
            and payment["recipient_id"] == group["user_id"]
        ):
            page.update(_load(group, api))
            _check_new_receipt(group, page, payment)
        raise


def _submit(api, group, page, review):
    payment = review["payment"]
    if "id" in payment:
        if _receipt(group, page, payment["id"]) != payment:
            raise PageError(409, "request_conflict")
        _check_limit(page, payment)
        result = _call(api, "POST", f"/api/repayments/{payment['id']}/confirm")
    else:
        result = _create(api, group, page, review)
    try:
        _checked_payment(result, group["id"])
    except (KeyError, TypeError, ValueError) as error:
        raise PageError(503, "uncertain") from error
    if any(result.get(key) != value for key, value in payment.items()):
        raise PageError(503, "uncertain")
    if result.get("status") == "confirmed":
        session["balance_notice"] = (
            "Payment confirmed. Check your updated balance below."
        )
    elif result.get("status") == "pending" and payment["payer_id"] == group["user_id"]:
        session["balance_notice"] = (
            "Payment recorded. Waiting for the recipient to confirm."
        )
    else:
        raise PageError(503, "uncertain")
    return redirect(request.path, code=303)


def _post(group, api, page):
    action = request.form.get("action")
    previous = session.pop("balance_review", None)
    scope = [group["id"], group["user_id"]]
    if action in ("save", "back"):
        if (
            not previous
            or previous["scope"] != scope
            or request.form.get("key") != previous["key"]
        ):
            raise PageError(409, "request_conflict")
        if action == "save":
            return _submit(api, group, page, previous)
        if "id" not in previous["payment"]:
            page.update(member=previous["member"], amount=previous["amount"])
        return None

    member = request.form.get("member", "")
    amount = request.form.get("amount", "").strip()
    if action == "review":
        try:
            payment = _payment(group, page, member, amount)
        except ValueError as error:
            page.update(error=str(error), member=member, amount=amount)
            return None
    elif action == "receipt":
        payment = _receipt(group, page, request.form.get("payment_id"))
        _check_limit(page, payment)
        member = amount = ""
    else:
        raise PageError(400, "request_conflict")
    page["review"] = session["balance_review"] = {
        "scope": scope,
        "key": str(uuid4()),
        "payment": payment,
        "member": member,
        "amount": amount,
    }
    return None


def balance_page(group, api):
    """Render balances without passing the host's session or invite data to Jinja."""
    try:
        page = _load(group, api)
        if request.method == "POST":
            response = _post(group, api, page)
            if response is not None:
                return response
        status = 400 if "error" in page else 200
    except PageError as error:
        if not error.conflict:
            return render_template("balances.html", failure=error.message), error.status
        page["conflict"] = error.conflict
        status = error.status
    return (
        render_template(
            "balances.html",
            group={
                k: group[k] for k in ("id", "name", "member_ids", "names", "user_id")
            },
            csrf_token=session.get("csrf_token", ""),
            dollars=dollars,
            notice=session.pop("balance_notice", None),
            **page,
        ),
        status,
    )
