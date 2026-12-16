#!/bin/sh
# From the repository root, exercise the real image without a database.
set -eu
image=$(docker build -q api)
container=$(docker run --rm -d --network none "$image")
trap 'docker stop "$container" >/dev/null' EXIT

docker exec -i "$container" python - <<'PY'
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

assert os.getuid() != 0
base = "http://127.0.0.1:5002/api/"
for attempt in range(30):
    try:
        with urlopen(base + "health", timeout=3) as response:
            assert response.status == 200 and json.load(response) == {"status": "ok"}
        break
    except URLError:
        time.sleep(0.5)
else:
    raise RuntimeError("Gunicorn did not serve the health endpoint")

try:
    urlopen(base + "ready", timeout=5)
except HTTPError as error:
    assert error.code == 503 and json.load(error) == {"ready": False}
else:
    raise AssertionError("Readiness succeeded without MongoDB")
print("API image passed liveness and unavailable database checks")
PY
