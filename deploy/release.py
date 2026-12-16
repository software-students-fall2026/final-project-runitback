"""Point one DigitalOcean service at a tested image and wait until it is live.

Usage: python -m deploy.release SERVICE NAMESPACE/REPOSITORY TAG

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


def deploy(app_id, service, repository, tag):
    """Set the tag and wait for an active deployment that uses it.

    The API and web workflows update the same spec. If one overwrites the
    other's tag, the next pass reads the new spec and sets the tag again.
    """
    for _ in range(DEPLOY_ATTEMPTS):
        app = doctl("get", app_id)
        image = find_image(app["spec"], service, repository)
        active = app.get("active_deployment") or {}
        if image.get("tag") != tag:
            image["tag"] = tag
            doctl("update", app_id, "--spec", "-", spec=app["spec"])
        elif active.get("phase") == "ACTIVE" and (
            find_image(active["spec"], service, repository).get("tag") == tag
        ):
            return app["default_ingress"].rstrip("/")
        time.sleep(WAIT)
    raise ReleaseError(f"{service} did not become active. Check its deployment logs")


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
    """Release one service and report where it is running."""
    service, repository, tag = args
    app_id = os.environ.get("DO_APP_ID")
    if not app_id:
        raise ReleaseError("set the DO_APP_ID variable")
    origin = deploy(app_id, service, repository, tag)
    check_ready(origin)
    print(f"{service} {tag} is live at {origin}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except ReleaseError as problem:
        sys.exit(f"Release failed: {problem}")
