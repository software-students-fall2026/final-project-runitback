#!/bin/sh
# Build disposable features using the real Dockerfiles and ignore rules.
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

for service in api web; do
    src="$tmp/$service"
    mkdir -p "$src/features/bills" "$src/static" "$src/templates/bills" \
        "$src/features/tests" "$src/.venv"
    cp "$service/Dockerfile" "$service/.dockerignore" "$service/requirements.txt" "$src/"
    touch "$src/__init__.py" "$src/app.py" "$src/features/__init__.py" \
        "$src/features/bills/__init__.py" "$src/helper.py" \
        "$src/features/bills/data.json" "$src/static/site.css" \
        "$src/templates/bills/list.html" "$src/features/tests/dummy" \
        "$src/.venv/dummy" "$src/features/dummy.log"
    for dummy in .env .env.local sample.env dummy.pem dummy.key credentials-test.json secrets.json; do
        echo 'dummy' > "$src/$dummy"
        echo 'dummy' > "$src/features/$dummy"
    done
    echo 'VALUE = 42' > "$src/features/bills/routes.py"

    image=$(docker build -q "$src")
    docker run --rm -i --network none "$image" python - "$service" <<'PY'
import sys
from importlib import import_module
from pathlib import Path

service = sys.argv[1]
root = Path(service)
import_module(f"{service}.helper")
assert import_module(f"{service}.features.bills.routes").VALUE == 42
for asset in ("features/bills/data.json", "static/site.css", "templates/bills/list.html"):
    assert (root / asset).is_file(), asset
for excluded in (".venv", "features/tests", "features/dummy.log"):
    assert not (root / excluded).exists(), excluded
for pattern in (".env*", "*.env", "*.pem", "*.key", "credentials*.json", "secrets.*"):
    assert not list(root.rglob(pattern)), pattern
print(service, "package, assets and dummy secret exclusions passed")
PY
done
