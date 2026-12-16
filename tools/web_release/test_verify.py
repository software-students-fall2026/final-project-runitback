"""Exercise the offline verifier with synthetic files only."""

import json
from pathlib import Path

import pytest

from verify import main

EXAMPLE = Path(__file__).with_name("example.json")
ARGS = [
    "--repository",
    "example/web",
    "--service",
    "web",
    "--sha",
    "a" * 40,
    "--rollback-sha",
    "b" * 40,
]


def test_targets(tmp_path):
    """Each mode accepts only its own deployed image."""
    rollback = [*ARGS, "--target", "rollback"]
    assert main([str(EXAMPLE), *ARGS]) == 0
    assert main([str(EXAMPLE), *rollback]) == 1
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    data["image"] = data["rollback_image"]
    path = tmp_path / "restored.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert main([str(path), *rollback]) == 0
    assert main([str(path), *ARGS]) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("service", "api"),
        ("phase", "active"),
        ("phase", "FAILED"),
        ("status", 503),
        ("status", "200"),
        ("status", 200.0),
        ("ready", False),
        ("ready", 1),
        ("ready", "true"),
        ("ready", None),
        ("image", "other/web:" + "a" * 40),
        ("image", "example/web:latest"),
        ("image", "example/web:" + "c" * 40),
        ("rollback_image", "example/web:" + "c" * 40),
        ("rollback_image", "other/web:" + "b" * 40),
        ("extra", "unexpected"),
        ("ready", "missing"),
    ],
)
def test_reject_summary(tmp_path, field, value):
    """A single invalid observation must fail verification."""
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    if value == "missing":
        del data[field]
    else:
        data[field] = value
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert main([str(path), *ARGS]) == 1


@pytest.mark.parametrize(
    "flag,value",
    [
        ("--repository", "registry/example/web"),
        ("--repository", "example/web:tag"),
        ("--service", " "),
        ("--sha", "a" * 39),
        ("--sha", "a" * 41),
        ("--rollback-sha", "g" * 40),
        ("--rollback-sha", "A" * 40),
        ("--rollback-sha", "a" * 40),
        ("--target", "unknown"),
    ],
)
def test_invalid_expectations(flag, value):
    """Reject malformed or indistinguishable targets."""
    with pytest.raises(SystemExit) as error:
        main([str(EXAMPLE), *ARGS, flag, value])
    assert error.value.code == 2


@pytest.mark.parametrize("target", ["release", "rollback"])
@pytest.mark.parametrize("flag", ["--sha", "--rollback-sha"])
def test_zero_commit(tmp_path, target, flag):
    """Git's all-zero ID names no commit, even if the evidence matches it."""
    args = [*ARGS, "--target", target, flag, "0" * 40]
    old = "a" if flag == "--sha" else "b"
    data = json.loads(EXAMPLE.read_text(encoding="utf-8").replace(old * 40, "0" * 40))
    if target == "rollback":
        data["image"] = data["rollback_image"]
    path = tmp_path / "zero.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        main([str(path), *args])
    assert error.value.code == 2


@pytest.mark.parametrize("raw", [None, b"{", b"\xff", b'{"ready":false,"ready":true}'])
def test_unreadable(tmp_path, raw):
    """Missing, ambiguous and malformed inputs fail cleanly."""
    path = tmp_path / "bad.json"
    if raw is not None:
        path.write_bytes(raw)
    with pytest.raises(SystemExit) as error:
        main([str(path), *ARGS])
    assert error.value.code == 2
