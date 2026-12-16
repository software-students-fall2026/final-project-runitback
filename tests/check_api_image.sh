#!/bin/sh
# Run from the repository root. Optionally tag the exact image that passed.
# Only remove resources this check created.
set -eu
run_id=$(python -c 'import uuid; print(uuid.uuid4().hex)')
tag="runitback-api:ci-$run_id"
image=
network=
mongo=
api=

cleanup() {
    status=$?
    if [ -n "$api" ]; then docker rm -fv "$api" || status=1; fi
    if [ -n "$mongo" ]; then docker rm -fv "$mongo" || status=1; fi
    if [ -n "$network" ]; then docker network rm "$network" || status=1; fi
    if [ -n "$image" ]; then docker image rm "$image" || status=1; fi
    exit "$status"
}
# Snapshots need a replica set. Its empty storage needs initiating on every start.
initiate="try { rs.status() } catch (e) { if (e.code !== 94) throw e; rs.initiate({_id:'rs0',members:[{_id:0,host:'mongo:27017'}]}) } quit(db.hello().isWritablePrimary ? 0 : 1)"
start_mongo() {
    docker start "$mongo"
    docker exec "$mongo" timeout 60 sh -c 'until mongosh --quiet --eval "$0"; do sleep 1; done' "$initiate"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

docker build -t "$tag" api
image=$tag
created=$(docker network create --internal "runitback-api-$run_id")
network=$created
# Register each container for cleanup before starting it. Restart with empty data.
created=$(docker create --network "$network" --network-alias mongo \
    --tmpfs /data/db --tmpfs /data/configdb mongo:8.0 --replSet rs0 --bind_ip_all)
mongo=$created
created=$(docker create --network "$network" --pull=never \
    -e 'MONGO_URI=mongodb://mongo:27017/?replicaSet=rs0' -e "MONGO_DBNAME=ci_$run_id" "$image")
api=$created

probe() {
    docker exec -i "$api" python -I - "$1" < tests/check_api_http.py
}

start_mongo
docker start "$api"
probe ready
docker stop "$mongo"
probe unavailable
start_mongo
probe ready
if [ -n "${1:-}" ]; then docker tag "$image" "$1"; fi
