"""Point the DigitalOcean app at a commit's tested images and wait for them.

Usage: python -m deploy.release SERVICE NAMESPACE TAG

SERVICE is the one whose image was just published. Run one release at a time.
Both services share an app spec that can only be replaced as a whole, so two
releases at once could each undo the other's tag.

Needs an authenticated doctl and the app ID in DO_APP_ID. The app spec holds
encrypted settings, so this never prints it.
"""

import json
import os
import subprocess
import sys
import time
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import urlopen

SERVICES = ("web", "api")
WAIT = 10
DEPLOY_ATTEMPTS = 90
READY_ATTEMPTS = 18


class ReleaseError(RuntimeError):
    """Explain why a release stopped, without any app settings."""


def _problem(output):
    """Read the error that doctl writes as JSON, ignoring anything else."""
    try:
        return str(json.loads(output)["errors"][0]["detail"])[:300]
    except (ValueError, LookupError, TypeError):
        return "no details"


def doctl(*args, spec=None):
    """Run an app command and return its first app."""
    result = subprocess.run(
        ["doctl", "apps", *args, "--output", "json"],
        input=None if spec is None else json.dumps(spec),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise ReleaseError(f"doctl apps {args[0]} failed: {_problem(result.stdout)}")
    try:
        return json.loads(result.stdout)[0]
    except (ValueError, LookupError) as error:
        raise ReleaseError(f"doctl apps {args[0]} returned no app") from error


def find_image(spec, service, repository):
    """Return the service's image, refusing any other repository or a digest."""
    images = [
        row.get("image") or {}
        for row in spec.get("services") or []
        if row.get("name") == service
    ]
    if len(images) != 1:
        raise ReleaseError(f"expected one service named {service}")
    image = images[0]
    name = f"{image.get('registry')}/{image.get('repository')}"
    if image.get("registry_type") != "DOCKER_HUB" or name != repository:
        raise ReleaseError(f"{service} does not use {repository} on Docker Hub")
    if image.get("digest"):
        raise ReleaseError(f"{service} is pinned to a digest instead of a tag")
    return image


def get_tags(spec, namespace):
    """Return the image tag of each service."""
    return {
        service: find_image(spec, service, f"{namespace}/runitback-{service}").get(
            "tag"
        )
        for service in SERVICES
    }


def is_published(repository, tag):
    """Ask Docker Hub whether this commit's image exists."""
    url = f"https://hub.docker.com/v2/repositories/{repository}/tags/{tag}"
    for _ in range(3):
        try:
            with urlopen(url, timeout=10):
                return True
        except HTTPError as error:
            error.close()
            if error.code == 404:
                return False
        except (OSError, HTTPException):
            pass
        time.sleep(WAIT)
    raise ReleaseError(f"Docker Hub did not answer for {repository}")


def choose_tags(app_id, namespace, released, tag):
    """Move every service with an image for this commit, not just the caller's.

    GitHub drops a waiting release when a newer one joins the queue. Whichever
    release runs last must therefore also cover the one that was dropped.
    """
    tags = get_tags(doctl("get", app_id)["spec"], namespace)
    for service in SERVICES:
        repository = f"{namespace}/runitback-{service}"
        if service == released or is_published(repository, tag):
            tags[service] = tag
    return tags


def deploy(app_id, namespace, tags):
    """Set every tag in one update and wait until all of them are active."""
    for _ in range(DEPLOY_ATTEMPTS):
        app = doctl("get", app_id)
        if get_tags(app["spec"], namespace) != tags:
            for row in app["spec"]["services"]:
                if row["name"] in tags:
                    row["image"]["tag"] = tags[row["name"]]
            doctl("update", app_id, "--spec", "-", spec=app["spec"])
        elif is_live(app, namespace, tags):
            return app["default_ingress"].rstrip("/")
        time.sleep(WAIT)
    raise ReleaseError("the deployment did not become active. Check its logs")


def is_live(app, namespace, tags):
    """Both the saved spec and the running deployment must have every tag."""
    active = app.get("active_deployment") or {}
    return (
        active.get("phase") == "ACTIVE"
        and get_tags(app["spec"], namespace) == tags
        and get_tags(active["spec"], namespace) == tags
    )


def check_ready(origin):
    """Require web, the API and MongoDB to answer together over HTTPS."""
    if not origin.startswith("https://"):
        raise ReleaseError("the app has no HTTPS address")
    for _ in range(READY_ATTEMPTS):
        try:
            with urlopen(origin + "/ready", timeout=10) as response:
                body = json.load(response)
                if isinstance(body, dict) and body.get("ready") is True:
                    return
        except HTTPError as error:
            error.close()
        except (OSError, HTTPException, ValueError):
            pass
        time.sleep(WAIT)
    raise ReleaseError(f"{origin}/ready did not report ready")


def main(args):
    """Release this commit, then confirm that nothing replaced it meanwhile."""
    released, namespace, tag = args
    app_id = os.environ.get("DO_APP_ID")
    if not app_id:
        raise ReleaseError("set the DO_APP_ID variable")
    if released not in SERVICES:
        raise ReleaseError(f"unknown service {released}")
    tags = choose_tags(app_id, namespace, released, tag)
    origin = deploy(app_id, namespace, tags)
    check_ready(origin)
    if not is_live(doctl("get", app_id), namespace, tags):
        raise ReleaseError("another change replaced the released tags")
    for service, live in tags.items():
        print(f"{service} {live} is live at {origin}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except ReleaseError as problem:
        sys.exit(f"Release failed: {problem}")
