#!/bin/sh
# Run from the repository root. Only remove resources this check created.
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
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

docker build -t "$tag" api
image=$tag
created=$(docker network create --internal "runitback-api-$run_id")
network=$created
# Register each container for cleanup before starting it. Restart with empty data.
created=$(docker create --network "$network" --network-alias mongo \
    --tmpfs /data/db --tmpfs /data/configdb mongo:8.0)
mongo=$created
created=$(docker create --network "$network" --pull=never \
    -e MONGO_URI=mongodb://mongo:27017 -e "MONGO_DBNAME=ci_$run_id" "$image")
api=$created

probe() {
    docker exec -i "$api" python -I - "$1" < tests/check_api_http.py
}

docker start "$mongo"
docker start "$api"
probe ready
docker stop "$mongo"
probe unavailable
docker start "$mongo"
probe ready
