#!/bin/sh
# Use a separate project and volume so the developer's database stays intact.
set -eu
project="runitback-test-$(date +%s)-$$"
compose() { docker compose -p "$project" "$@"; }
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

wait_ready
curl -fsS http://127.0.0.1:5001/ | grep -q 'Backend API: Connected'
compose exec -T api python - <<'PYTHON'
from api.app import create_app

db = create_app().extensions["mongo"]
assert db.name == "runitback"
db.probe.insert_one({"_id": "check"})
PYTHON
compose stop mongo
test "$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' "$api/ready")" = 503
curl -fsS "$api/health" | grep -q '"status":"ok"'
compose up -d --force-recreate mongo
wait_ready
compose exec -T api python - <<'PYTHON'
from api.app import create_app

db = create_app().extensions["mongo"]
assert db.probe.find_one({"_id": "check"}) is not None
PYTHON
compose exec -T api python - < tests/check_expense_store.py
echo 'Web, API, MongoDB recovery and volume persistence passed'
