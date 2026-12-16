#!/bin/sh
# Use a separate project and volume so the developer's database stays intact.
set -eu
cd "$(dirname "$0")/.."
project="runitback-test-$(date +%s)-$$"
compose() {
    docker compose --env-file /dev/null -f "$PWD/docker-compose.yml" -p "$project" "$@"
}

# Verify the effective database and volume before even installing the cleanup trap.
config=$(compose config --format json)
printf '%s' "$config" | python3 -c '
import json
import sys

project = sys.argv[1]
config = json.load(sys.stdin)
services = config["services"]
env = services["api"]["environment"]
volumes = config.get("volumes", {})
volume = volumes.get("mongo-rs-data", {})
mounts = services["mongo"].get("volumes", [])
if (
    config["name"] != project
    or env.get("MONGO_URI") != "mongodb://mongo:27017/?replicaSet=rs0"
    or env.get("MONGO_DBNAME") != "runitback"
    or set(volumes) != {"mongo-rs-data"}
    or volume.get("name") != project + "_mongo-rs-data"
    or volume.get("external")
    or volume.get("driver_opts")
    or volume.get("driver", "local") != "local"
    or len(mounts) != 1
    or mounts[0]["type"] != "volume"
    or mounts[0].get("source") != "mongo-rs-data"
    or mounts[0]["target"] != "/data/db"
):
    sys.exit("Unsafe Compose recovery configuration")
' "$project"
echo "Isolation verified for $project" >&2
trap 'compose down -v --rmi local' EXIT
compose up --build -d --wait --wait-timeout 90

api=http://127.0.0.1:5002/api
wait_ready() {
    for attempt in $(seq 1 30); do
        if curl -fs --max-time 4 "$api/ready" | grep -q '"ready":true'; then
            return
        fi
        sleep 1
    done
    echo 'MongoDB did not become ready' >&2
    exit 1
}

check_page() {
    page=$(curl -fsS --max-time 6 http://127.0.0.1:5001/status)
    echo "$page" | grep -q 'Backend API: Connected'
    echo "$page" | grep -q "Database: $1"
}

wait_ready
check_page Ready
# Readiness proves the API can reach MongoDB. Check the same address from web.
mongo_ip=$(compose exec -T api python -c 'import socket; print(socket.gethostbyname("mongo"))')
compose exec -T web python - "$mongo_ip" <<'PYTHON'
import socket
import sys
from ipaddress import IPv4Address

address = str(IPv4Address(sys.argv[1]))
with socket.create_connection(("api", 5002), timeout=3):
    pass
try:
    connection = socket.create_connection((address, 27017), timeout=3)
except OSError:
    print("Web can reach the API but cannot connect directly to MongoDB")
else:
    connection.close()
    sys.exit("Web unexpectedly reached the MongoDB port")
PYTHON

compose exec -T api python - <<'PYTHON'
from api.app import create_app

db = create_app().extensions["mongo"]
assert db.name == "runitback"
db.probe.insert_one({"_id": "check"})
PYTHON
compose stop mongo
test "$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' "$api/ready")" = 503
curl -fsS "$api/health" | grep -q '"status":"ok"'
check_page Unavailable
compose up -d --force-recreate mongo
wait_ready
check_page Ready
compose exec -T api python - <<'PYTHON'
from api.app import create_app

db = create_app().extensions["mongo"]
assert db.probe.find_one({"_id": "check"}) is not None
PYTHON
echo 'Web, API, MongoDB recovery and volume persistence passed'
compose exec -T api python - < tests/check_expense_store.py
compose exec -T api python - < tests/check_settlement.py
compose exec -T api python - < tests/check_departures.py
