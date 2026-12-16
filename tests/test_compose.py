"""Check Compose configuration without starting containers or touching volumes."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(
    not shutil.which("docker"), reason="Requires Docker CLI"
)


def recovery_commands(tmp_path, env):
    """Allow only config inspection. Simulate a startup failure and observe cleanup."""
    command = """
    docker() {
        case "$*" in
            *" config --format json") command docker "$@" ;;
            *" up "*) echo up; return 1 ;;
            *" down "*) echo down ;;
            *) echo unexpected; return 1 ;;
        esac
    }
    . ./tests/check_compose.sh
    """
    (tmp_path / "tests").mkdir()
    shutil.copy(ROOT / "tests/check_compose.sh", tmp_path / "tests")
    return subprocess.run(
        ["sh", "-c", command, "tests/check_compose.sh"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("override", ["docker-compose.override.yml", "local.yml"])
def test_ignore_overrides(tmp_path, override):
    """Development overrides must not redirect the recovery test."""
    shutil.copy(ROOT / "docker-compose.yml", tmp_path)
    (tmp_path / override).write_text(
        "services:\n  api:\n    environment:\n      MONGO_URI: mongodb://other.invalid:27017\n"
        "volumes:\n  mongo-rs-data:\n    name: unrelated-data\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env.pop("COMPOSE_FILE", None)
    if override == "local.yml":
        env["COMPOSE_FILE"] = "docker-compose.yml:local.yml"
    result = recovery_commands(tmp_path, env)
    assert result.stdout.splitlines() == ["up", "down"], result.stderr
    assert "Isolation verified" in result.stderr


@pytest.mark.parametrize(
    "before, after",
    [
        ("mongodb://mongo:27017", "mongodb://other.invalid:27017"),
        ("mongo-rs-data:\n", "mongo-rs-data:\n    name: unrelated-data\n"),
        ("mongo-rs-data:/data/db", "./local:/data/db"),
    ],
)
def test_unsafe_configuration(tmp_path, before, after):
    """Abort before startup and cleanup if the base file itself is unsafe."""
    base = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert before in base
    (tmp_path / "docker-compose.yml").write_text(
        base.replace(before, after), encoding="utf-8"
    )
    result = recovery_commands(tmp_path, os.environ.copy())
    assert result.returncode != 0
    assert result.stdout == ""
    assert "Unsafe" in result.stderr


def test_service_networks():
    """Only the API bridges the two networks. MongoDB has no host port."""
    output = subprocess.check_output(
        [
            "docker",
            "compose",
            "--env-file",
            os.devnull,
            "-f",
            "docker-compose.yml",
            "config",
            "--format",
            "json",
        ],
        cwd=ROOT,
        text=True,
    )
    services = json.loads(output)["services"]
    web, api, mongo = (
        set(services[name]["networks"]) for name in ("web", "api", "mongo")
    )
    assert web & api
    assert api & mongo
    assert not web & mongo
    assert not services["mongo"].get("ports")
