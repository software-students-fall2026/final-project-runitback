#!/bin/sh
# Run from the repository root. Optionally tag the exact image that passed.
set -eu
project="web-ci-$(openssl rand -hex 8)"
WEB_SMOKE_KEY=$(openssl rand -hex 32)
export WEB_SMOKE_KEY

compose() {
    docker compose --env-file /dev/null -p "$project" \
        -f docker-compose.yml -f tests/compose.web-ci.yml "$@"
}

probe() {
    compose exec -T web python - "$1" <<'PY'
import sys
from pathlib import Path

import requests


def get(path, status=200):
    response = requests.get(
        "http://127.0.0.1:8080" + path, timeout=6, allow_redirects=False
    )
    if response.status_code != status:
        sys.exit(f"{path} returned {response.status_code}, expected {status}")
    return response


ready = sys.argv[1] == "ready"
if get("/health").json() != {"status": "ok"}:
    sys.exit("Invalid web health response")
if get("/ready", 200 if ready else 503).json().get("ready") is not ready:
    sys.exit("Web readiness did not match API availability")
if ready:
    for page in ("/login", "/signup"):
        get(page)
    for name in ("tests", "env.example"):
        if Path("/app/web", name).exists():
            sys.exit(f"Unexpected image content: {name}")
print("Web health and readiness verified:", sys.argv[1])
PY
}

cleanup() {
    status=$?
    compose down --volumes || status=1
    # Compose --rmi local can also remove the release tag on the tested image.
    for service in web api; do
        if docker image inspect "$project-$service" >/dev/null 2>&1; then
            docker image rm "$project-$service" || status=1
        fi
    done
    exit "$status"
}

trap cleanup EXIT
trap 'exit 1' HUP INT TERM
compose up --detach --build --wait --wait-timeout 180
probe ready
compose stop api
probe unavailable
compose up --detach --wait --wait-timeout 90 api
probe ready
if [ -n "${1:-}" ]; then
    image=$(compose images -q web)
    docker tag "$image" "$1"
    test "$(docker image inspect "$image" --format '{{.Id}}')" = \
        "$(docker image inspect "$1" --format '{{.Id}}')"
fi
