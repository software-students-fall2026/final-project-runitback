"""Exercise releases against a fake App Platform, without doctl or a network."""

import json
from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import pytest

from deploy import release

ORIGIN = "https://runitback.ondigitalocean.app"
SECRET = "EV[1:encrypted]"


def service(name, tag="old"):
    """One service like those in deploy/app.yaml."""
    return {
        "name": name,
        "image": {
            "registry_type": "DOCKER_HUB",
            "registry": "team",
            "repository": f"runitback-{name}",
            "tag": tag,
        },
        "envs": [{"key": "TOKEN", "type": "SECRET", "value": SECRET}],
    }


class Platform:
    """Deploy each updated spec on the second read after the update."""

    def __init__(self):
        self.spec = {"name": "runitback", "services": [service("web"), service("api")]}
        self.active = {"phase": "ACTIVE", "spec": deepcopy(self.spec)}
        self.updates, self.reads, self.on_read = [], 0, {}

    def run(self, command, **options):
        """Stand in for subprocess.run."""
        assert command[:2] == ["doctl", "apps"] and command[3] == "app-id"
        if command[2] == "update":
            assert command[4:6] == ["--spec", "-"]
            self.spec = json.loads(options["input"])
            self.updates.append(deepcopy(self.spec))
            self.reads = 0
        else:
            self.reads += 1
            if self.reads == 2:
                self.active = {"phase": "ACTIVE", "spec": deepcopy(self.spec)}
            self.on_read.pop(len(self.updates), lambda: None)()
        app = {"spec": self.spec, "active_deployment": self.active}
        app["default_ingress"] = ORIGIN
        return SimpleNamespace(returncode=0, stdout=json.dumps([app]))

    def tags(self):
        """Tags that are running now."""
        return {
            row["name"]: row["image"]["tag"] for row in self.active["spec"]["services"]
        }


@pytest.fixture(name="platform", autouse=True)
def fake_platform(monkeypatch):
    """Replace doctl and waiting."""
    platform = Platform()
    monkeypatch.setattr(release.subprocess, "run", platform.run)
    monkeypatch.setattr(release.time, "sleep", lambda _seconds: None)
    monkeypatch.setenv("DO_APP_ID", "app-id")
    return platform


def ready(body=b'{"ready": true}'):
    """A successful HTTPS response."""
    return BytesIO(body)


def test_release_changes_only_its_own_tag(platform, capsys):
    """Keep the other service and the encrypted settings exactly as they were."""
    before = deepcopy(platform.spec)
    with patch.object(release, "urlopen", return_value=ready()) as get:
        release.main(["api", "team/runitback-api", "new"])
    before["services"][1]["image"]["tag"] = "new"
    assert platform.updates == [before]
    assert platform.tags() == {"web": "old", "api": "new"}
    get.assert_called_once_with(ORIGIN + "/ready", timeout=10)
    output = capsys.readouterr()
    assert "api new is live" in output.out
    assert SECRET not in output.out + output.err


def test_live_tag_is_not_deployed_again(platform):
    """Rerunning a finished release must not restart the app."""
    assert release.deploy("app-id", "web", "team/runitback-web", "old") == ORIGIN
    assert not platform.updates


def test_release_recovers_from_a_lost_update(platform):
    """The web workflow may write a spec that it read before this update."""

    def overwrite():
        platform.spec["services"][0]["image"]["tag"] = "web-new"
        platform.spec["services"][1]["image"]["tag"] = "old"

    platform.on_read[1] = overwrite
    release.deploy("app-id", "api", "team/runitback-api", "new")
    assert len(platform.updates) == 2
    assert platform.tags() == {"web": "web-new", "api": "new"}


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"repository": "other"}, "does not use"),
        ({"registry": "someone"}, "does not use"),
        ({"registry_type": "DOCR"}, "does not use"),
        ({"digest": "sha256:0"}, "digest"),
    ],
)
def test_unexpected_image_is_never_replaced(platform, change, reason):
    """Refuse to repoint a service that someone configured differently."""
    platform.spec["services"][1]["image"].update(change)
    with pytest.raises(release.ReleaseError, match=reason):
        release.deploy("app-id", "api", "team/runitback-api", "new")
    assert not platform.updates


def test_missing_service_is_an_error(platform):
    """A typo in the app must not look like a successful release."""
    platform.spec["services"].pop()
    with pytest.raises(release.ReleaseError, match="one service named api"):
        release.deploy("app-id", "api", "team/runitback-api", "new")


def test_failed_deployment_times_out(platform):
    """DigitalOcean keeps the old deployment active when the new one fails."""
    run = platform.run

    def stuck(command, **options):
        result = run(command, **options)
        platform.reads = 0
        return result

    with (
        patch.object(release.subprocess, "run", stuck),
        pytest.raises(release.ReleaseError, match="did not become active"),
    ):
        release.deploy("app-id", "api", "team/runitback-api", "new")
    assert platform.tags()["api"] == "old"


@pytest.mark.parametrize(
    ("status", "stdout", "message"),
    [
        (1, '{"errors":[{"detail":"401 Unable to authenticate"}]}', "401 Unable"),
        (1, f"unexpected {SECRET}", "get failed: no details"),
        (0, "[]", "returned no app"),
        (0, "not json", "returned no app"),
    ],
)
def test_doctl_errors_hide_other_output(status, stdout, message):
    """Show doctl's own explanation but no unrecognized output."""
    result = SimpleNamespace(returncode=status, stdout=stdout)
    with (
        patch.object(release.subprocess, "run", return_value=result),
        pytest.raises(release.ReleaseError, match=message) as error,
    ):
        release.doctl("get", "app-id")
    assert SECRET not in str(error.value)


def test_ready_waits_for_every_service():
    """Retry while the app restarts, and accept only a true readiness value."""
    down = HTTPError(ORIGIN, 503, "", {}, BytesIO(b'{"ready": false}'))
    replies = [URLError("starting"), down, ready(b"<html>"), ready(b'{"ready": 1}')]
    with patch.object(release, "urlopen", side_effect=[*replies, ready()]) as get:
        release.check_ready(ORIGIN)
    assert get.call_count == 5


def test_never_ready_fails():
    """A live deployment without its database is not a release."""
    with (
        patch.object(release, "urlopen", side_effect=URLError("down")),
        pytest.raises(release.ReleaseError, match="did not report ready"),
    ):
        release.check_ready(ORIGIN)
    with pytest.raises(release.ReleaseError, match="HTTPS"):
        release.check_ready("http://runitback.example")


def test_app_id_is_required(monkeypatch):
    """Explain the missing setting instead of calling doctl without it."""
    monkeypatch.delenv("DO_APP_ID")
    with pytest.raises(release.ReleaseError, match="DO_APP_ID"):
        release.main(["api", "team/runitback-api", "new"])
