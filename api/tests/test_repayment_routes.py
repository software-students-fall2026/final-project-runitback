"""Exercise the protected Flask flow with independent, local test doubles."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from bson import ObjectId
from flask import Flask, abort, make_response, request
from pymongo.errors import NetworkTimeout, PyMongoError

from api.app import create_app
from api.repayment_routes import create_repayment_blueprint
from api.repayments import departure_status
from api.tests import test_repayments as sample

GROUP = ObjectId(sample.DINNER)
BALANCES = f"/api/groups/{GROUP}/balances"
HISTORY = f"/api/groups/{GROUP}/repayments"
CONFIRM = f"/api/repayments/{sample.PAYMENT}/confirm"
ROUTES = [("GET", BALANCES), ("GET", HISTORY), ("POST", HISTORY), ("POST", CONFIRM)]
SENDER = {"Authorization": "Bearer dummy-sender"}
RECIPIENT = {"Authorization": "Bearer dummy-recipient"}
OUTSIDER = {"Authorization": "Bearer dummy-outsider"}


@pytest.fixture(name="context")
def route_context():
    """Only the test app registers routes. The session and member lists are separate."""
    app = Flask(__name__)
    app.testing = True
    store = sample.SnapshotStore(sample.dinner())
    actors = {
        SENDER["Authorization"]: ObjectId(sample.THEO),
        RECIPIENT["Authorization"]: ObjectId(sample.BRIAN),
        OUTSIDER["Authorization"]: ObjectId(sample.OTHER),
    }
    members = {ObjectId(uid) for uid in sample.MEMBERS}
    session = Mock(side_effect=lambda: actors.get(request.headers.get("Authorization")))
    member = Mock(side_effect=lambda group, actor: group == GROUP and actor in members)

    def lookup(payment_id):
        with store.lock:
            for group in store.groups.values():
                if payment_id in group.repayments:
                    return group.group_id
        return None

    store.group_id_for = Mock(side_effect=lookup)
    app.register_blueprint(create_repayment_blueprint(session, member, store))
    return SimpleNamespace(
        app=app, client=app.test_client(), store=store, session=session, member=member
    )


def response_body(response, status):
    """Protected success and error replies are JSON and cannot be cached."""
    assert response.status_code == status
    assert response.is_json and response.cache_control.no_store
    return response.get_json()


def submit(client, actor=None, amount=1000, key=None):
    """Simulate one submission, keeping a supplied key for an intentional replay."""
    if actor is None:
        actor = SENDER
    headers = {**actor, "Idempotency-Key": str(uuid4()) if key is None else key}
    return client.post(HISTORY, json=sample.transfer(amount), headers=headers)


@pytest.fixture(name="pending")
def pending_payment(context):
    """Insert the shared $10 send through the protected API with fixed server data."""
    with patch("api.repayments.ObjectId", return_value=sample.PAYMENT), patch(
        "api.repayments._now", return_value=sample.SENT
    ):
        row = response_body(submit(context.client), 201)
    context.session.reset_mock()
    context.member.reset_mock()
    return row


def test_disabled_in_production():
    """The production app does not expose any of the proposed routes."""
    with patch("api.app.MongoClient"):
        client = create_app().test_client()
    for method, path in ROUTES:
        assert client.open(path, method=method).status_code == 404


def check_dinner(context, owed):
    """Verify exact balances and both original bills independently of history."""
    response = context.client.get(BALANCES, headers=SENDER)
    assert response_body(response, 200) == [
        {"user_id": uid, "balance_cents": cents}
        for uid, cents in zip(sample.MEMBERS, [owed, 0, -owed], strict=True)
    ]
    bills = context.store.read(sample.DINNER).expenses
    assert bills == sample.dinner().expenses
    assert sum(row["amount_cents"] for row in bills) == 9000


def test_dinner_flow(context):
    """A send reserves $10. Brian confirms by ID and a repeat preserves the time."""
    client = context.client
    check_dinner(context, 3000)
    assert response_body(client.get(HISTORY, headers=RECIPIENT), 200) == []
    key = str(uuid4())
    with patch("api.repayments.ObjectId", return_value=sample.PAYMENT), patch(
        "api.repayments._now", return_value=sample.SENT
    ):
        pending = response_body(submit(client, key=key), 201)
    assert pending == dict(
        sample.transfer(),
        id=sample.PAYMENT,
        group_id=sample.DINNER,
        status="pending",
        created_at=sample.SENT,
        confirmed_at=None,
    )
    assert response_body(submit(client, key=key), 200) == pending
    assert (
        context.store.read(sample.DINNER).available_cents(sample.THEO, sample.BRIAN)
        == 2000
    )
    assert response_body(submit(client, amount=999, key=key), 409) == {
        "error": "request_conflict"
    }
    assert response_body(submit(client, amount=2001), 409) == {"error": "overpayment"}
    assert response_body(submit(client, RECIPIENT), 409) == {
        "error": "request_conflict"
    }
    assert response_body(client.get(HISTORY, headers=RECIPIENT), 200) == [pending]
    check_dinner(context, 3000)
    with patch("api.repayments._now", return_value=sample.RECEIVED):
        confirmed = response_body(client.post(CONFIRM, headers=RECIPIENT), 200)
    assert confirmed == dict(pending, status="confirmed", confirmed_at=sample.RECEIVED)
    check_dinner(context, 2000)
    assert response_body(client.post(CONFIRM, headers=RECIPIENT), 200) == confirmed
    assert response_body(client.get(HISTORY, headers=SENDER), 200) == [confirmed]
    check_dinner(context, 2000)
    receipt = response_body(submit(client, RECIPIENT, 2000), 201)
    assert receipt["status"] == "confirmed" and receipt["id"] != sample.PAYMENT
    assert context.store.attempts == [0, 1, 2]
    check_dinner(context, 0)


@pytest.mark.parametrize("method,path", ROUTES)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer unknown"}])
def test_unauthenticated(context, method, path, headers):
    """Reject absent and unknown sessions before resolving any object."""
    response = context.client.open(path, method=method, headers=headers)
    assert response_body(response, 401) == {"error": "invalid_session"}
    context.session.assert_called_once_with()
    context.member.assert_not_called()
    context.store.group_id_for.assert_not_called()
    assert not context.store.attempts


@pytest.mark.parametrize("method,path", ROUTES)
@pytest.mark.usefixtures("pending")
def test_outsider(context, method, path):
    """Authenticate an outsider but never read the financial snapshot for them."""
    with patch.object(context.store, "read") as read:
        response = context.client.open(path, method=method, headers=OUTSIDER)
    assert response_body(response, 403) == {"error": "forbidden"}
    context.session.assert_called_once_with()
    context.member.assert_called_once_with(GROUP, ObjectId(sample.OTHER))
    read.assert_not_called()


@pytest.mark.parametrize("method,path", ROUTES)
@pytest.mark.usefixtures("pending")
def test_membership_revoked_in_snapshot(context, method, path):
    """A successful membership callback alone cannot grant access."""
    context.store.groups[sample.DINNER].member_ids.remove(sample.BRIAN)
    response = context.client.open(
        path,
        method=method,
        headers={**RECIPIENT, "Idempotency-Key": str(uuid4())},
        json=sample.transfer(500),
    )
    assert response_body(response, 403) == {"error": "forbidden"}
    context.member.assert_called_once_with(GROUP, ObjectId(sample.BRIAN))
    assert context.store.attempts == [0]


@pytest.mark.parametrize("value", [None, 1, {"allowed": True}])
def test_member_must_return_true(context, value):
    """Even a truthy non-boolean result cannot authorize a payment."""
    context.member.side_effect = None
    context.member.return_value = value
    assert response_body(submit(context.client), 403) == {"error": "forbidden"}
    assert not context.store.attempts


def test_actor_must_be_object_id(context):
    """A raw ID string is not the promised validator result."""
    context.session.side_effect = None
    context.session.return_value = sample.THEO
    assert response_body(submit(context.client), 401) == {"error": "invalid_session"}
    context.member.assert_not_called()


@pytest.mark.parametrize(
    "callback,status,code",
    [
        ("session", 401, "invalid_session"),
        ("session", 503, "unavailable"),
        ("member", 403, "forbidden"),
        ("member", 404, "not_found"),
    ],
)
def test_validator_aborts(context, callback, status, code):
    """Map a validator's abort response to the agreed public codes."""

    def reject(*_args):
        abort(make_response({"error": "internal_detail"}, status))

    getattr(context, callback).side_effect = reject
    assert response_body(submit(context.client), status) == {"error": code}
    assert not context.store.attempts


def test_confirmation_authority(context, pending):
    """Neither caller identity nor payment details come from the body or query."""
    spoof = dict(sample.transfer(1), actor_id=sample.BRIAN, group_id=sample.OTHER)
    path = f"{CONFIRM}?group_id={sample.OTHER}&actor_id={sample.BRIAN}"
    denied = context.client.post(path, headers=SENDER, json=spoof)
    assert response_body(denied, 403) == {"error": "forbidden"}
    context.member.assert_called_once_with(GROUP, ObjectId(sample.THEO))
    assert context.store.attempts == [0]
    result = context.client.post(path, headers=RECIPIENT, json=spoof)
    saved = response_body(result, 200)
    assert saved == dict(
        pending, status="confirmed", confirmed_at=saved["confirmed_at"]
    )
    context.member.assert_called_with(GROUP, ObjectId(sample.BRIAN))


@pytest.mark.parametrize(
    "path", ["/api/groups/bad/balances", "/api/repayments/bad/confirm", CONFIRM]
)
def test_missing_resource(context, path):
    """An invalid path ID or missing payment grants no group access."""
    method = "POST" if path.endswith("/confirm") else "GET"
    response = context.client.open(path, method=method, headers=RECIPIENT)
    assert response_body(response, 404) == {"error": "not_found"}
    context.member.assert_not_called()


def test_invalid_group_lookup(context):
    """Normalize payment IDs and reject malformed results before membership."""
    context.store.group_id_for.side_effect = None
    context.store.group_id_for.return_value = "bad"
    response = context.client.post(
        f"/api/repayments/{'A' * 24}/confirm", headers=RECIPIENT
    )
    assert response_body(response, 503) == {"error": "unavailable"}
    context.store.group_id_for.assert_called_once_with("a" * 24)
    context.member.assert_not_called()


@pytest.mark.parametrize(
    "data,status,code",
    [
        ([], 400, "invalid_amount"),
        (sample.transfer(True), 400, "invalid_amount"),
        (sample.transfer(recipient=sample.THEO), 400, "self_payment"),
        (dict(sample.transfer(), actor_id=sample.BRIAN), 403, "forbidden"),
        (dict(sample.transfer(), status="confirmed"), 403, "forbidden"),
        (dict(sample.transfer(), created_at=sample.SENT), 403, "forbidden"),
    ],
)
def test_invalid_payloads(context, data, status, code):
    """Only the three allowed JSON inputs can create a transfer."""
    headers = {**SENDER, "Idempotency-Key": str(uuid4())}
    response = context.client.post(HISTORY, json=data, headers=headers)
    assert response_body(response, status) == {"error": code}
    assert not context.store.attempts


def test_key_required(context):
    """The submission key comes only from the header."""
    response = context.client.post(
        f"{HISTORY}?key={uuid4()}", headers=SENDER, json=sample.transfer()
    )
    assert response_body(response, 409) == {"error": "request_conflict"}
    assert not context.store.attempts


@pytest.mark.parametrize("content_type", ["application/json", "text/plain"])
def test_invalid_json(context, content_type):
    """A missing or malformed JSON body cannot fall back to the query string."""
    response = context.client.post(
        HISTORY,
        headers={**SENDER, "Idempotency-Key": str(uuid4())},
        data="{",
        content_type=content_type,
        query_string=sample.transfer(),
    )
    assert response_body(response, 400) == {"error": "invalid_amount"}
    assert not context.store.attempts


@pytest.mark.parametrize("source", ["session", "member", "read", "group_id_for"])
def test_dependency_failure(context, source):
    """Do not leak driver details from any injected dependency."""
    dependency = context if source in ("session", "member") else context.store
    if source == "read":
        context.store.read = Mock()
    fail = getattr(dependency, source)
    fail.side_effect = PyMongoError("internal")
    if source == "group_id_for":
        response = context.client.post(CONFIRM, headers=RECIPIENT)
    else:
        response = submit(context.client)
    assert response_body(response, 503) == {"error": "unavailable"}
    fail.assert_called_once()
    assert not context.store.attempts


def test_uncertain_create(context):
    """A driver timeout after the commit requires a history reload, never a resend."""
    save = context.store.save_if_current

    def lose_response(*args):
        assert save(*args)
        raise NetworkTimeout("internal")

    with patch.object(
        context.store, "save_if_current", side_effect=lose_response
    ) as write:
        assert response_body(submit(context.client), 503) == {"error": "unavailable"}
        write.assert_called_once()
    history = response_body(context.client.get(HISTORY, headers=SENDER), 200)
    assert len(history) == 1 and history[0]["status"] == "pending"


def test_deleted_bills(context):
    """Ignore both a minimal deletion marker and a deleted bill retaining its data."""
    group = context.store.groups[sample.DINNER]
    marker = {
        "group_id": sample.DINNER,
        "creator_id": sample.BRIAN,
        "submission_key": "a" * 32,
        "deleted": True,
    }
    group.expenses.extend(
        [marker, dict(sample.bill(sample.BRIAN, sample.THEO, 3000), deleted=True)]
    )
    response = context.client.get(BALANCES, headers=SENDER)
    rows = response_body(response, 200)
    assert [row["balance_cents"] for row in rows] == [3000, 0, -3000]
    assert response_body(submit(context.client, amount=3001), 409) == {
        "error": "overpayment"
    }
    assert (
        response_body(submit(context.client, RECIPIENT, 3000), 201)["status"]
        == "confirmed"
    )
    assert departure_status(context.store.read(sample.DINNER), sample.THEO).can_leave


@pytest.mark.usefixtures("pending")
def test_deleted_bill_before_confirmation(context):
    """Removing the pizza bill eliminates Brian's credit before confirmation."""
    group = context.store.read(sample.DINNER)
    group.expenses[0]["deleted"] = True
    context.store.groups[sample.DINNER] = replace(group, version=group.version + 1)
    response = context.client.post(CONFIRM, headers=RECIPIENT)
    assert response_body(response, 409) == {"error": "overpayment"}
    assert context.store.attempts == [0]
    assert (
        context.store.read(sample.DINNER).repayments[sample.PAYMENT]["status"]
        == "pending"
    )


def test_stale_submission_rechecks_membership(context):
    """A stale write reloads membership before attempting another reservation."""
    save = context.store.save_if_current

    def remove_first(snapshot, payment, key):
        current = context.store.read(sample.DINNER)
        current.member_ids.remove(sample.THEO)
        context.store.groups[sample.DINNER] = replace(
            current, version=current.version + 1
        )
        return save(snapshot, payment, key)

    with patch.object(
        context.store, "save_if_current", side_effect=remove_first
    ) as write:
        assert response_body(submit(context.client), 403) == {"error": "forbidden"}
        write.assert_called_once()
    assert not context.store.read(sample.DINNER).repayments


def test_concurrent_submissions(context):
    """Force two protected $20 requests to validate against the same $30."""

    def send():
        return submit(context.app.test_client(), amount=2000)

    results = sample.race(context.store, send, send)
    created, denied = sorted(results, key=lambda response: response.status_code)
    pending = response_body(created, 201)
    assert response_body(denied, 409) == {"error": "overpayment"}
    assert response_body(context.client.get(HISTORY, headers=SENDER), 200) == [pending]
    assert (
        context.store.read(sample.DINNER).available_cents(sample.THEO, sample.BRIAN)
        == 1000
    )
    check_dinner(context, 3000)
