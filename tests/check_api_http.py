"""Check Gunicorn over container loopback without publishing a host port."""

import json
import os
import sys
import time
from http.client import HTTPConnection


def get(endpoint):
    """Read a single response, including error bodies, without following redirects."""
    connection = HTTPConnection("127.0.0.1", 5002, timeout=4)
    try:
        connection.request("GET", f"/api/{endpoint}")
        response = connection.getresponse()
        return response.status, json.load(response)
    finally:
        connection.close()


def probe(state):
    """Allow startup and reconnection time, but require the exact outage response."""
    if os.getuid() == 0:
        raise RuntimeError("API container runs as root")
    ready = {"ready": True, "unavailable": False}[state]
    deadline = time.monotonic() + 45
    while True:
        try:
            if get("health") != (200, {"status": "ok"}):
                raise RuntimeError("Unexpected liveness response")
            status, body = get("ready")
            if (
                status not in (200, 503)
                or body != {"ready": status == 200}
                or not isinstance(body["ready"], bool)
            ):
                raise RuntimeError("Unexpected readiness response")
            if body["ready"] is ready:
                print(f"API health 200, readiness {status}")
                return
            if not ready:
                raise RuntimeError("API reported ready with MongoDB stopped")
        except ConnectionRefusedError:
            if not ready:
                raise
        if time.monotonic() >= deadline:
            raise TimeoutError("API did not become ready")
        time.sleep(1)


if __name__ == "__main__":
    probe(sys.argv[1])
