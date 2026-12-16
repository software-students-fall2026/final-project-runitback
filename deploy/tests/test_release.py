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
        self.updates, self.reads = [], 0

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


def run_release(platform, name, tag, published, at_ready=lambda: None):
    """Run one release while Docker Hub holds the published (service, tag) pairs."""

    def answer(url, timeout):
        assert timeout == 10
        if url == ORIGIN + "/ready":
            at_ready()
            return ready()
        prefix = "https://hub.docker.com/v2/repositories/team/runitback-"
        assert url.startswith(prefix)
        other, wanted = url.removeprefix(prefix).split("/tags/")
        if (other, wanted) in published:
            return BytesIO(b"{}")
        raise HTTPError(url, 404, "", {}, BytesIO())

    with patch.object(release, "urlopen", side_effect=answer):
        release.main([name, "team", tag])
    return platform.tags()


ORDERS = [("api", "web"), ("web", "api")]


@pytest.mark.parametrize(("first", "second"), ORDERS)
def test_both_services_end_on_the_new_tag(platform, first, second, capsys):
    """The second release must keep the first one's tag, in either order."""
    before = deepcopy(platform.spec)
    published = {(first, "new")}
    assert run_release(platform, first, "new", published) == {
        first: "new",
        second: "old",
    }
    published.add((second, "new"))
    assert run_release(platform, second, "new", published) == {
        "web": "new",
        "api": "new",
    }
    # Only the tags changed. Encrypted settings are sent back untouched.
    for row in before["services"]:
        row["image"]["tag"] = "new"
    assert platform.spec == platform.updates[-1] == before
    output = capsys.readouterr()
    assert f"{first} new is live" in output.out
    assert SECRET not in output.out + output.err


@pytest.mark.parametrize(("dropped", "last"), ORDERS)
def test_last_release_covers_a_dropped_one(platform, dropped, last):
    """GitHub keeps one waiting job, so the earlier of two may never run."""
    published = {(dropped, "new"), (last, "new")}
    assert run_release(platform, last, "new", published) == {"web": "new", "api": "new"}
    assert len(platform.updates) == 1


@pytest.mark.parametrize(("first", "second"), ORDERS)
def test_replaced_tag_fails_the_release(platform, first, second):
    """Success means that both tags are still live at the very end."""

    def overwrite():
        for row in platform.active["spec"]["services"]:
            row["image"]["tag"] = "new" if row["name"] == second else "old"

    published = {(first, "new"), (second, "new")}
    with pytest.raises(release.ReleaseError, match="replaced the released tags"):
        run_release(platform, first, "new", published, at_ready=overwrite)


def test_live_tags_are_not_deployed_again(platform):
    """Rerunning a finished release must not restart the app."""
    run_release(platform, "web", "old", {("web", "old"), ("api", "old")})
    assert not platform.updates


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
        run_release(platform, "web", "new", {("web", "new")})
    assert not platform.updates


def test_missing_service_is_an_error(platform):
    """A typo in the app must not look like a successful release."""
    platform.spec["services"].pop()
    with pytest.raises(release.ReleaseError, match="one service named api"):
        run_release(platform, "web", "new", {("web", "new")})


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
        run_release(platform, "api", "new", {("api", "new")})
    assert platform.tags()["api"] == "old"


def test_docker_hub_outage_stops_the_release():
    """An unknown answer must not be mistaken for a missing image."""
    broken = HTTPError("", 500, "", {}, BytesIO())
    with patch.object(release, "urlopen", side_effect=[broken, URLError("x"), ready()]):
        assert release.is_published("team/runitback-api", "new")
    with (
        patch.object(release, "urlopen", side_effect=URLError("down")),
        pytest.raises(release.ReleaseError, match="Docker Hub did not answer"),
    ):
        release.is_published("team/runitback-api", "new")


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
        release.main(["api", "team", "new"])


def test_unknown_service_is_rejected():
    """A wrong workflow input must not deploy anything."""
    with pytest.raises(release.ReleaseError, match="unknown service"):
        release.main(["database", "team", "new"])


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("snapshot", ["desired", "active"])
@pytest.mark.parametrize("reverse", [False, True])
def test_peer_tag_regression(platform, order, snapshot, reverse, capsys):
    """Reject a peer-only rollback between readiness and the final app read."""
    released, peer = order
    if reverse:
        platform.spec["services"].reverse()
        platform.active["spec"]["services"].reverse()

    def regress_peer():
        spec = platform.spec if snapshot == "desired" else platform.active["spec"]
        images = {row["name"]: row["image"] for row in spec["services"]}
        assert images[released]["tag"] == images[peer]["tag"] == "new"
        images[peer]["tag"] = "old"

    published = {(released, "new"), (peer, "new")}
    with pytest.raises(release.ReleaseError, match="replaced the released tags"):
        run_release(platform, released, "new", published, at_ready=regress_peer)
    output = capsys.readouterr()
    assert "is live" not in output.out + output.err
