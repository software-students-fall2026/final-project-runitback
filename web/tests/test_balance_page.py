"""Exercise the balances page with Flask's in-process client and fixture API only."""

from html import unescape
import re
from unittest.mock import Mock, call
from uuid import UUID, uuid4

import pytest
from requests import Timeout

from web.balance_page import dollars
from web.tests.balance_preview import (
    BASE,
    BRIAN,
    GROUP,
    MIHIR,
    NAMES,
    PAYMENT,
    PENDING,
    THEO,
    DinnerAPI,
    create_app,
)

READS = [call("GET", BASE + "/balances"), call("GET", BASE + "/repayments")]
RECEIPT = {"action": "receipt", "payment_id": PAYMENT}
CONFIRM = f"/api/repayments/{PAYMENT}/confirm"


def _review(member=BRIAN, amount="10.01"):
    return {"action": "review", "member": member, "amount": amount}


def _key(response):
    assert response.status_code == 200
    key = re.search(r'name="key" value="([^"]+)"', response.text)[1]
    assert UUID(key).version == 4
    return key


def _save(client, key, **extra):
    return client.post("/", data={"action": "save", "key": key, **extra})


@pytest.mark.parametrize(
    "scenario, signed_balance, pending, action",
    [
        ("theo", "−$30.00", "Outgoing", "Who did you pay?"),
        ("brian", "+$30.00", "Incoming", "Who paid you?"),
    ],
)
def test_partial_balance(scenario, signed_balance, pending, action):
    """Pending affects availability but never the displayed official balance."""
    client = create_app(scenario).test_client()
    page = client.get(f"/?user_id={MIHIR}")
    html = unescape(page.text)
    assert page.status_code == 200
    assert "Your balance</h2>" in html and f">{signed_balance}</b>" in html
    assert ('class="hero negative"' in html) == (scenario == "theo")
    assert f"{pending} · Pending</strong>" in html
    assert "Available to record</span><strong>$20.00" in html
    assert "$10.00" in html and action in html
    assert "Confirm receipt" not in html and "Mark as sent" not in html
    assert ('value="receipt"' in html) == (scenario == "brian")
    assert 'name="viewport"' in html and 'for="amount"' in html
    assert client.get("/static/balances.css").status_code == 200


def test_edit_then_record_partial_payment():
    """Only the reviewed parties and exact cents go to the API."""
    api = Mock(wraps=DinnerAPI(THEO))
    client = create_app(api=api).test_client()
    review = client.post("/", data=_review(amount="2.5"))
    first = _key(review)
    assert "From</dt><dd>You" in review.text and "To</dt><dd>Brian" in review.text
    assert "Amount</dt><dd>$2.50" in review.text and "Mark as sent" in review.text
    back = client.post("/", data={"action": "back", "key": first})
    assert 'value="2.5"' in back.text and 'name="member"' in back.text
    key = _key(client.post("/", data=_review()))
    assert key != first
    assert api.call_args_list == READS * 3
    saved = _save(client, key, payer_id=MIHIR, member=MIHIR, amount="999")
    assert saved.status_code == 303
    assert api.call_args_list == READS * 4 + [
        call(
            "POST",
            BASE + "/repayments",
            json={"payer_id": THEO, "recipient_id": BRIAN, "amount_cents": 1001},
            headers={"Idempotency-Key": key},
        )
    ]
    page = client.get(saved.location)
    assert "Payment recorded" in page.text
    assert '<b class="debt">−$30.00</b>' in page.text and "$9.99" in page.text
    assert _save(client, key).status_code == 409


def test_recipient_records_a_different_payment():
    """A direct receipt changes balances and leaves the existing pending row alone."""
    api = Mock(wraps=DinnerAPI(BRIAN))
    client = create_app("brian", api).test_client()
    review = client.post("/", data=_review(THEO, "19.99"))
    assert "Record as received" in review.text and "Back and edit" in review.text
    key = _key(review)
    assert api.call_args_list == READS
    assert _save(client, key).status_code == 303
    api.assert_called_with(
        "POST",
        BASE + "/repayments",
        json={"payer_id": THEO, "recipient_id": BRIAN, "amount_cents": 1999},
        headers={"Idempotency-Key": key},
    )
    page = client.get("/")
    assert "Incoming · Pending" in page.text
    assert '<b class="credit">+$10.01</b>' in page.text and "$0.01" in page.text
    assert "Confirmed" in page.text


def _assert_pending_conflict(response, data):
    assert response.status_code == 409
    assert 'role="alert"' in response.text and 'value="save"' not in response.text
    assert "$10.00 payment from Theo is already pending" in response.text
    assert "Choose “Review receipt”" in response.text
    assert "record it after resolving all matches" in response.text
    for row in data.history:
        assert f'name="payment_id" value="{row["id"]}"' in response.text
        assert row["status"] == "pending" and row["confirmed_at"] is None
    assert data.net == {BRIAN: 3000, MIHIR: 0, THEO: -3000}
    assert not data.submissions


@pytest.mark.parametrize("count", [1, 2, 3])
def test_matching_direct_receipt_requires_explicit_id(count):
    """Even a single match needs review, including when all funds are reserved."""
    data = DinnerAPI(BRIAN)
    data.history = [{**PENDING, "id": f"{i+6:024x}"} for i in range(count)]
    api = Mock(wraps=data)
    client = create_app("brian", api).test_client()
    blocked = client.post("/", data=_review(THEO, "10.0"))
    _assert_pending_conflict(blocked, data)
    assert api.call_args_list == READS
    assert len(data.history) == count
    key = _key(client.post("/", data=RECEIPT))
    assert _save(client, key).status_code == 303
    api.assert_called_with("POST", CONFIRM)
    assert data.history[0]["status"] == "confirmed"
    assert all(row["status"] == "pending" for row in data.history[1:])
    if count == 1:
        new = _key(client.post("/", data=_review(THEO, "10.00")))
        assert _save(client, new).status_code == 303
        assert len(data.history) == 2 and data.history[1]["id"] != PAYMENT
        assert data.net[BRIAN] == 1000


def test_matching_item_appears_after_review():
    """The final read catches a new pending send before any create request."""
    data = DinnerAPI(BRIAN)
    data.history.clear()
    api = Mock(wraps=data)
    client = create_app("brian", api).test_client()
    key = _key(client.post("/", data=_review(THEO, "10.00")))
    data.history.append(PENDING.copy())
    _assert_pending_conflict(_save(client, key), data)
    assert api.call_args_list == READS * 2
    assert data.history == [PENDING]


def test_matching_item_arrives_during_create():
    """A conflict after the last read refreshes the receipt choices without retrying."""
    data = DinnerAPI(BRIAN)
    data.history.clear()

    def insert_before_create(method, path, **options):
        if method == "POST":
            data.history.append(PENDING.copy())
        return data(method, path, **options)

    client = create_app("brian", insert_before_create).test_client()
    key = _key(client.post("/", data=_review(THEO, "10")))
    _assert_pending_conflict(_save(client, key), data)
    assert data.history == [PENDING]


def test_fixture_replay_precedes_new_receipt_conflict():
    """An existing UUID returns the saved receipt even if a new match now exists."""
    data = DinnerAPI(BRIAN)
    data.history.clear()
    payment = {"payer_id": THEO, "recipient_id": BRIAN, "amount_cents": 1000}
    key = str(uuid4())
    status, saved = data.record(payment, key)
    assert status == 201 and saved["status"] == "confirmed"
    data.history.append(PENDING.copy())
    assert data.record(payment, key) == (200, saved)
    conflict = (409, {"error": "request_conflict"})
    assert data.record(payment, str(uuid4())) == conflict
    assert data.record({**payment, "amount_cents": 999}, key) == conflict
    assert data.history == [saved, PENDING] and data.net[BRIAN] == 2000


def test_independent_equal_sends():
    """A new sender submission can represent a second equal transfer."""
    data = DinnerAPI(THEO)
    client = create_app("theo", data).test_client()
    key = _key(client.post("/", data=_review(BRIAN, "10")))
    assert _save(client, key).status_code == 303
    assert len(data.history) == 2 and data.history[1]["id"] != PAYMENT
    assert all(row["status"] == "pending" for row in data.history)
    assert data.net[BRIAN] == 3000


def test_same_amount_from_different_payer():
    """A pending payment from Theo does not block a receipt from Mihir."""
    data = DinnerAPI(BRIAN)
    data.net.update({MIHIR: -1000, THEO: -2000})
    client = create_app("brian", data).test_client()
    key = _key(client.post("/", data=_review(MIHIR, "10")))
    assert _save(client, key).status_code == 303
    assert data.history[0] == PENDING and data.net[MIHIR] == 0


@pytest.mark.parametrize("cents", [1000, 3000])
def test_confirm_saved_receipt(cents):
    """The saved pending amount does not reserve itself again at confirmation."""
    data = DinnerAPI(BRIAN)
    data.history[0]["amount_cents"] = cents
    api = Mock(wraps=data)
    client = create_app("brian", api).test_client()
    if cents == 3000:
        page = client.get("/")
        assert 'name="amount"' not in page.text
        assert "Available to record</span><strong>$0.00" in page.text
    review = client.post("/", data={**RECEIPT, "amount": "0.01"})
    assert "From</dt><dd>Theo" in review.text and "To</dt><dd>You" in review.text
    assert f"Amount</dt><dd>{dollars(cents)}" in review.text
    assert 'datetime="2026-12-16T01:00:00Z"' in review.text
    if cents == 1000:
        assert (
            "After confirmation" in review.text and ">+$20.00</strong>" in review.text
        )
    assert "Confirm receipt" in review.text and ">Back<" in review.text
    assert 'name="amount"' not in review.text
    assert data.net == {BRIAN: 3000, MIHIR: 0, THEO: -3000}
    assert all(c.args[0] == "GET" for c in api.call_args_list)
    assert _save(client, _key(review), payment_id=MIHIR).status_code == 303
    api.assert_called_with("POST", CONFIRM)
    page = client.get("/")
    assert "Confirmed" in page.text and "Incoming · Pending" not in page.text
    assert 'datetime="2026-12-16T01:30:00Z"' in page.text
    assert 'value="receipt"' not in page.text
    assert ("You’re all settled" in page.text) == (cents == 3000)
    assert data.net == {BRIAN: 3000 - cents, MIHIR: 0, THEO: cents - 3000}
    assert client.post("/", data=RECEIPT).status_code == 409


def test_review_one_of_two_receipts_then_back():
    """Equal amounts from one sender remain distinguishable by time and ID."""
    data = DinnerAPI(BRIAN)
    second = {**PENDING, "id": f"{7:024x}", "created_at": "2026-12-16T01:10:00Z"}
    data.history.append(second)
    client = create_app("brian", data).test_client()
    review = client.post("/", data={**RECEIPT, "payment_id": second["id"]})
    assert "01:10 UTC" in review.text.split("</dl>")[0]
    page = client.post("/", data={"action": "back", "key": _key(review)})
    assert page.text.count("Incoming · Pending") == 2
    assert data.history == [PENDING, second]
    key = _key(client.post("/", data=RECEIPT))
    data.history[0]["amount_cents"] -= 1
    assert _save(client, key).status_code == 409
    assert data.history[0]["status"] == "pending"


def test_settled_empty_and_no_history():
    """No row, a zero balance and a new group with no payments are distinct."""
    page = create_app("mihir").test_client().get("/")
    assert "Settled</b>" in page.text
    history = page.text.split('id="history"', 1)[1]
    assert "<strong>Theo " in history and " Brian</strong>" in history
    assert "<form" not in page.text
    empty = create_app("empty").test_client().get("/")
    assert "No balances yet" in empty.text and "$0.00" not in empty.text
    api = DinnerAPI(THEO)
    api.history.clear()
    page = create_app(api=api).test_client().get("/")
    assert "No repayments yet" in page.text
    assert "Available to record</span><strong>$30.00" in page.text


@pytest.mark.parametrize("reserved, limit", [(1900, 1100), (900, 1300)])
def test_reserve_across_other_members(monkeypatch, reserved, limit):
    """Theo paid Sam and Mihir paid Brian. The tighter limit wins."""
    sam = f"{5:024x}"
    monkeypatch.setitem(GROUP, "names", {**NAMES, sam: "Sam"})
    monkeypatch.setitem(GROUP, "member_ids", list(GROUP["names"]))
    data = DinnerAPI(THEO)
    data.net = {BRIAN: 2000, MIHIR: -1000, THEO: -3000, sam: 2000}
    data.history = [
        {**PENDING, "recipient_id": sam, "amount_cents": reserved},
        {**PENDING, "id": f"{7:024x}", "payer_id": MIHIR, "amount_cents": 700},
    ]
    client = create_app(api=data).test_client()
    page = client.get("/")
    assert page.text.count('name="member"') == 2
    assert f"Up to </span>{dollars(limit)}" in page.text
    assert f'data-limit="{limit // 100}.{limit % 100:02d}"' in page.text
    bad = client.post("/", data=_review(amount=str(limit // 100) + ".01"))
    assert bad.status_code == 400 and f"up to {dollars(limit)}" in bad.text
    key = _key(client.post("/", data=_review(amount=str(limit // 100))))
    data.history[1 if reserved == 900 else 0]["amount_cents"] += 1
    assert _save(client, key).status_code == 409
    assert not data.submissions


@pytest.mark.parametrize(
    "amount", ["", "0", "0.00", "-1", "+3", "20.01", "1e1", "0.001", "1,00", "9" * 50]
)
def test_invalid_amounts(amount):
    """Reject extra precision, overpayments and non-dollar input without rounding."""
    api = Mock(wraps=DinnerAPI(THEO))
    response = create_app(api=api).test_client().post("/", data=_review(amount=amount))
    assert response.status_code == 400
    assert 'role="alert"' in response.text and 'aria-invalid="true"' in response.text
    assert 'value="save"' not in response.text
    assert api.call_args_list == READS


@pytest.mark.parametrize("member", [THEO, MIHIR, "", "unknown"])
def test_invalid_member(member):
    """An ineligible recipient cannot be supplied manually."""
    api = Mock(wraps=DinnerAPI(THEO))
    response = create_app(api=api).test_client().post("/", data=_review(member))
    assert response.status_code == 400 and 'role="alert"' in response.text
    assert 'aria-invalid="true"' not in response.text
    assert api.call_args_list == READS


def test_wrong_actor_and_obsolete_review():
    """A browser cannot approve an outgoing payment or carry a review across users."""
    api = Mock(wraps=DinnerAPI(THEO))
    client = create_app(api=api).test_client()
    assert client.post("/", data=RECEIPT).status_code == 403
    assert client.post("/", data={**RECEIPT, "payment_id": MIHIR}).status_code == 404
    assert _save(client, "no-review").status_code == 409
    key = _key(client.post("/", data=_review()))
    with client.session_transaction() as state:
        state["user_id"] = BRIAN
    assert _save(client, key).status_code == 409
    assert all(c.args[0] == "GET" for c in api.call_args_list)


@pytest.mark.parametrize(
    "status, code, message",
    [
        (401, "invalid_session", "Sign in again"),
        (403, "forbidden", "don’t have access"),
        (404, "not_found", "no longer available"),
        (503, "unavailable", "couldn’t load"),
    ],
)
def test_read_failures(status, code, message):
    """Partial API success must not reveal group details or enable payments."""
    api = Mock(
        side_effect=[
            DinnerAPI(THEO)("GET", BASE + "/balances"),
            (status, {"error": code}),
        ]
    )
    page = create_app(api=api).test_client().get("/")
    assert page.status_code == status and message in page.text
    assert "Dinner" not in page.text and "Brian" not in page.text
    assert "<form" not in page.text


@pytest.mark.parametrize(
    "change",
    [
        {"status": "missing"},
        {"amount_cents": True},
        {"amount_cents": 10.1},
        {"group_id": BRIAN},
        {"id": "../bad"},
        {"created_at": "bad"},
        {"confirmed_at": "2026-12-16T02:00:00Z"},
    ],
)
def test_bad_history(change):
    """An invalid repayment cannot silently make funds look available."""
    api = DinnerAPI(THEO)
    api.history[0].update(change)
    page = create_app(api=api).test_client().get("/")
    assert page.status_code == 503 and "<form" not in page.text


def test_malformed_balances_and_missing_membership():
    """Access is checked before calling the adapter. Incomplete data fails closed."""
    data = DinnerAPI(THEO)
    api = Mock(wraps=data)
    client = create_app(api=api).test_client()
    with client.session_transaction() as state:
        state["user_id"] = f"{9:024x}"
    assert client.get("/").status_code == 403
    api.assert_not_called()
    client = create_app(api=api).test_client()
    data.net[MIHIR] = 0.0
    assert client.get("/").status_code == 503
    del data.net[MIHIR]
    assert client.get("/").status_code == 503
    data.net[MIHIR] = 0
    data.history.append(PENDING.copy())
    assert client.get("/").status_code == 503


@pytest.mark.parametrize(
    "body", [{"error": "unavailable"}, {}, {**PENDING, "amount_cents": 1}]
)
def test_unexpected_create_response(body):
    """Do not claim success on a failed, missing or mismatched payment."""
    data = DinnerAPI(THEO)
    reads = [data(*c.args) for c in READS]
    api = Mock(side_effect=reads * 2 + [(503 if "error" in body else 201, body)])
    client = create_app(api=api).test_client()
    page = _save(client, _key(client.post("/", data=_review())))
    assert page.status_code == 503 and "couldn’t tell" in page.text
    assert "<form" not in page.text


@pytest.mark.parametrize("code", ["overpayment", "request_conflict"])
def test_write_conflict(code):
    """A final API conflict requires a fresh read."""
    fixture = DinnerAPI(THEO)
    reads = [fixture(*c.args) for c in READS]
    api = Mock(side_effect=reads * 2 + [(409, {"error": code})])
    client = create_app(api=api).test_client()
    response = _save(client, _key(client.post("/", data=_review())))
    assert response.status_code == 409
    assert "Reload history" in response.text and "<form" not in response.text


def test_uncertain_create_reloads_without_resend():
    """A response can be lost after a successful create. Only history can tell."""
    fixture = DinnerAPI(THEO)

    def lose_response(method, path, **options):
        result = fixture(method, path, **options)
        if method == "POST":
            raise Timeout
        return result

    api = Mock(side_effect=lose_response)
    client = create_app(api=api).test_client()
    key = _key(client.post("/", data=_review(amount="0.01")))
    failed = _save(client, key)
    assert failed.status_code == 503 and "couldn’t tell" in failed.text
    assert "Reload history" in failed.text and "<form" not in failed.text
    assert _save(client, key).status_code == 409
    assert "$19.99" in client.get("/").text
    assert len(fixture.history) == 2
    assert sum(c.args[0] == "POST" for c in api.call_args_list) == 1
