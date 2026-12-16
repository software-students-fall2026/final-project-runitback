"""Exercise the balances page with Flask's in-process client and fixture API only."""

from html import unescape
import re
from unittest.mock import Mock, call
from uuid import UUID

import pytest

from web.tests.balance_preview import (
    BASE,
    BRIAN,
    MIHIR,
    PAYMENT,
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
    "scenario, label, pending, action",
    [
        ("theo", "You owe", "Outgoing", "Who did you pay?"),
        ("brian", "You're owed", "Incoming", "Who paid you?"),
    ],
)
def test_partial_balance(scenario, label, pending, action):
    """Pending affects availability but never the displayed official balance."""
    client = create_app(scenario).test_client()
    page = client.get(f"/?user_id={MIHIR}")
    html = unescape(page.text)
    assert page.status_code == 200
    assert f"{label}</h2>" in html and 'class="total">$30.00' in html
    assert f"{pending} · Pending</strong>" in html
    assert "Available to record</span><strong>$20.00" in html
    assert "$10.00" in html and action in html
    assert "Venmo, Zelle or cash" in html and "RunItBack only records" in html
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
    assert 'class="total">$30.00' in page.text and "$9.99" in page.text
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
    assert 'class="total">$10.01' in page.text and "$0.01" in page.text
    assert "Confirmed" in page.text
