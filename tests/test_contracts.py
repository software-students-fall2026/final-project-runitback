"""Keep the shared mock responses consistent while routes are developed."""

import json
import re
from pathlib import Path

DINNER = json.loads(Path(__file__).with_name("dinner.json").read_text(encoding="utf-8"))


def test_resource_ids():
    """Public IDs must be canonical even when every reference agrees."""
    resources = DINNER["users"] + [
        DINNER["group"],
        DINNER["expense"],
        DINNER["repayment"],
    ]
    for resource in resources:
        identifier = resource["id"]
        assert isinstance(identifier, str) and re.fullmatch("[0-9a-f]{24}", identifier)


def test_public_users_and_membership():
    """The group refers to public users and exposes no account internals."""
    users = DINNER["users"]
    for user in users:
        assert set(user) == {"id", "username"}
        assert re.fullmatch("[a-z0-9_]{3,32}", user["username"])
    group = DINNER["group"]
    assert group["member_ids"] == [user["id"] for user in users]
    assert group["owner_id"] in group["member_ids"]


def test_equal_split_example():
    """The lowest ID gets the extra cent despite being selected last."""
    expense = DINNER["expense"]
    for key, value in DINNER["expense_request"].items():
        assert expense[key] == value
    assert expense["group_id"] == DINNER["group"]["id"]
    members = DINNER["group"]["member_ids"]
    assert expense["creator_id"] in members
    assert expense["payer_id"] in members
    participants = expense["participant_ids"]
    assert set(participants).issubset(members)
    assert len(set(participants)) == len(participants)
    shares = expense["allocations"]
    assert len(shares) == len(participants)
    assert sum(row["amount_cents"] for row in shares) == expense["amount_cents"] == 1000
    first, second, third = sorted(expense["participant_ids"])
    assert {row["user_id"]: row["amount_cents"] for row in shares} == {
        first: 334,
        second: 333,
        third: 333,
    }


def test_repayment_example():
    """Bea settles her share and the original expense remains the only spend."""
    alex, bea, cam = DINNER["group"]["member_ids"]
    payment = DINNER["repayment"]
    assert payment["group_id"] == DINNER["group"]["id"]
    assert payment["payer_id"] == bea and payment["recipient_id"] == alex
    assert payment["status"] == "confirmed" and payment["amount_cents"] == 333
    balances = {row["user_id"]: row["balance_cents"] for row in DINNER["balances"]}
    assert len(DINNER["balances"]) == len(balances)
    assert balances == {alex: 333, bea: 0, cam: -333}
    assert DINNER["insights"] == {"total_cents": 1000, "expense_count": 1}
