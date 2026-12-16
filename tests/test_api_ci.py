"""Exercise the API image gate without Docker, network access or a database."""

import re
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest

from check_api_http import probe

HEALTH = (200, {"status": "ok"})
READY = (200, {"ready": True})
DOWN = (503, {"ready": False})


def test_workflow_gates():
    """Catch steps that skip failures or add delivery after the image check."""
    workflow = Path(".github/workflows/api.yml").read_text(encoding="utf-8")
    assert not re.search(r"\b(?:continue-on-error|if|needs)\s*:", workflow)
    assert "secrets." not in workflow
    assert "contents: read" in workflow
    assert "persist-credentials: false" in workflow
    assert re.findall(r"uses: (\S+)", workflow) == [
        "actions/checkout@v4",
        "actions/setup-python@v5",
    ]
    assert workflow.rstrip().endswith("run: sh tests/check_api_image.sh")


def test_outage_http():
    """Exercise the real probe's request paths and JSON decoding with stub sockets."""
    with (
        patch("check_api_http.os.getuid", return_value=1000),
        patch("check_api_http.HTTPConnection") as connection,
    ):
        health = BytesIO(b'{"status":"ok"}')
        health.status = 200
        down = BytesIO(b'{"ready":false}')
        down.status = 503
        client = connection.return_value
        client.getresponse.side_effect = [health, down]
        probe("unavailable")
        connection.assert_called_with("127.0.0.1", 5002, timeout=4)
        assert [call.args for call in client.request.call_args_list] == [
            ("GET", "/api/health"),
            ("GET", "/api/ready"),
        ]
        assert client.close.call_count == 2


def test_reject_root():
    """The image must keep the unprivileged user checked by the standalone test."""
    with patch("check_api_http.os.getuid", return_value=0), pytest.raises(RuntimeError):
        probe("ready")


@patch("check_api_http.os.getuid", return_value=1000)
@patch("check_api_http.time.sleep")
@patch("check_api_http.get")
def test_probes(get, sleep, _uid):
    """Allow startup delays and check both endpoints in all three phases."""
    get.side_effect = [ConnectionRefusedError, HEALTH, DOWN, HEALTH, READY]
    probe("ready")
    assert sleep.call_count == 2
    get.side_effect = [HEALTH, DOWN, HEALTH, READY]
    probe("unavailable")
    probe("ready")
    assert [call.args[0] for call in get.call_args_list] == [
        "health",
        *(["health", "ready"] * 4),
    ]


@pytest.mark.parametrize(
    "responses",
    [
        [(500, {"status": "ok"})],
        [HEALTH, READY],
        [HEALTH, (200, {"ready": False})],
        [HEALTH, (503, {"ready": 0})],
        [HEALTH, (503, {"ready": False, "detail": "internal"})],
    ],
)
def test_invalid_outage(responses):
    """A dead API or an incorrect outage response must fail immediately."""
    with (
        patch("check_api_http.os.getuid", return_value=1000),
        patch("check_api_http.get", side_effect=responses),
        pytest.raises(RuntimeError),
    ):
        probe("unavailable")


def test_no_recovery():
    """A prolonged outage cannot pass as a successful restart."""
    with (
        patch("check_api_http.os.getuid", return_value=1000),
        patch("check_api_http.get", side_effect=[HEALTH, DOWN]),
        patch("check_api_http.time.monotonic", side_effect=[0, 60]),
        pytest.raises(TimeoutError),
    ):
        probe("ready")


@pytest.fixture(name="run_image")
def image_runner(tmp_path):
    """Give the real shell script a private PATH with a recording Docker stub."""
    docker = tmp_path / "docker"
    docker.write_text(
        """#!/bin/sh
echo "$*" >> "$TRACE"
if [ "$(/usr/bin/wc -l < "$TRACE")" -eq "$FAIL_AT" ]; then
    echo unrelated
    exit 7
fi
case "$*" in
    "network create "*) echo network-id ;;
    "create "*mongo:8.0*) echo mongo-id ;;
    "create "*) echo api-id ;;
esac
""",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    (tmp_path / "python").symlink_to(sys.executable)

    def run(fail_at=0):
        trace = tmp_path / f"trace-{fail_at}"
        result = subprocess.run(
            ["/bin/sh", "tests/check_api_image.sh"],
            env={"PATH": str(tmp_path), "TRACE": str(trace), "FAIL_AT": str(fail_at)},
            check=False,
        )
        return result.returncode, trace.read_text(encoding="utf-8").splitlines()

    return run


def test_image_sequence(run_image):
    """Use only the built image, private database and the original API process."""
    status, commands = run_image()
    assert status == 0
    tag = commands[0].split()[2]
    run_id = tag.removeprefix("runitback-api:ci-")
    assert len(run_id) == 32
    initiate = [line for line in commands if line.startswith("exec mongo-id ")]
    assert len(initiate) == 2 and "rs.initiate(" in initiate[0]
    assert commands == [
        f"build -t {tag} api",
        f"network create --internal runitback-api-{run_id}",
        "create --network network-id --network-alias mongo "
        "--tmpfs /data/db --tmpfs /data/configdb mongo:8.0 --replSet rs0 --bind_ip_all",
        "create --network network-id --pull=never "
        "-e MONGO_URI=mongodb://mongo:27017/?replicaSet=rs0 "
        f"-e MONGO_DBNAME=ci_{run_id} {tag}",
        "start mongo-id",
        initiate[0],
        "start api-id",
        "exec -i api-id python -I - ready",
        "stop mongo-id",
        "exec -i api-id python -I - unavailable",
        "start mongo-id",
        initiate[0],
        "exec -i api-id python -I - ready",
        "rm -fv api-id",
        "rm -fv mongo-id",
        "network rm network-id",
        f"image rm {tag}",
    ]


@pytest.mark.parametrize("fail_at", range(1, 18))
def test_image_fails_closed(run_image, fail_at):
    """Every failed command blocks later work, with cleanup of owned resources only."""
    status, commands = run_image(fail_at)
    assert status != 0
    tag = commands[0].split()[2]
    cleanup = [
        "rm -fv api-id",
        "rm -fv mongo-id",
        "network rm network-id",
        f"image rm {tag}",
    ]
    # The first four commands acquire resources, the last four release them.
    remaining = min(fail_at - 1, len(cleanup), 17 - fail_at)
    assert commands[fail_at:] == cleanup[len(cleanup) - remaining :]
