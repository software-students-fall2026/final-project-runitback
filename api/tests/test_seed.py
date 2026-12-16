"""The sample data must match the team's shared example."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from bson import ObjectId
from werkzeug.security import check_password_hash

from api import seed

DINNER = json.loads(
    (Path(__file__).parents[2] / "tests/dinner.json").read_text(encoding="utf-8")
)


def test_seed_matches_example():
    """Use the shared IDs as ObjectIds and never store the plain password."""
    database = {"users": MagicMock(), "groups": MagicMock()}
    seed.seed(database, "dummy password")
    users = [call.args for call in database["users"].update_one.call_args_list]
    assert [
        {"id": str(query["_id"]), "username": update["$setOnInsert"]["username"]}
        for query, update in users
    ] == DINNER["users"]
    for _query, update in users:
        assert check_password_hash(update["$set"]["password_hash"], "dummy password")

    query, update = database["groups"].update_one.call_args.args
    group, example = update["$setOnInsert"], DINNER["group"]
    assert list(update) == ["$setOnInsert"]
    assert query["_id"] == ObjectId(example["id"]) and group["name"] == example["name"]
    assert group["owner_id"] == ObjectId(example["owner_id"])
    assert group["member_ids"] == [ObjectId(uid) for uid in example["member_ids"]]


def test_password_choice(monkeypatch, capsys):
    """Use the chosen password, otherwise a new one for each run."""
    monkeypatch.setenv("RUNITBACK_LOCAL_SEED", "1")
    with patch("api.seed.create_app"), patch("api.seed.seed") as run:
        monkeypatch.setenv("SEED_PASSWORD", "dummy password")
        seed.main()
        monkeypatch.delenv("SEED_PASSWORD")
        seed.main()
        seed.main()
    chosen, *generated = [call.args[1] for call in run.call_args_list]
    assert chosen == "dummy password"
    assert len(set(generated)) == 2 and all(len(value) >= 12 for value in generated)
    assert generated[0] in capsys.readouterr().out


@pytest.mark.parametrize(
    "enabled,password", [("0", "dummy password"), ("1", "short"), ("1", "a" * 129)]
)
def test_refusals(monkeypatch, enabled, password):
    """Stop before touching a public database or saving an unusable password."""
    monkeypatch.setenv("RUNITBACK_LOCAL_SEED", enabled)
    monkeypatch.setenv("SEED_PASSWORD", password)
    with patch("api.seed.create_app") as create, pytest.raises(SystemExit):
        seed.main()
    create.assert_not_called()
