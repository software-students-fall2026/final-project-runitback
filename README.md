# RunItBack

The Flask web app checks the Flask API over HTTP. The API connects to
MongoDB. For feature work see [API.md](API.md) and the
[shared example](tests/dinner.json). Run `.venv/bin/python -m pytest tests/test_contracts.py`
in the combined environment below to check the example. Authentication and
group features are still in development.

## Insights endpoint


The `GET /api/groups/{id}/insights` endpoint requires a Bearer session token and verifies group membership before returning spending data.

The Insights dashboard is available at `/groups/{id}/insights` and includes:

- Total group spending
- Individual expense share
- Amount paid by the current user
- Largest expense
- Spending over time
- Spending by group member

Use `month=YYYY-MM` for monthly insights, `year=YYYY` for yearly insights, or omit both for all-time results. Insights include saved expenses but exclude repayments.

See [API.md](API.md) for the response format and filtering contract.

The detailed metrics and dashboard have been implemented and tested using injected dependencies. Production authentication and full-stack integration remain pending.

## Start all three services

From the repository root with Docker Compose installed and ports 5001 and
5002 free, run:

```sh
docker compose up --build -d --wait
docker compose ps
curl -i http://127.0.0.1:5002/api/ready
```

Open [RunItBack](http://127.0.0.1:5001/) and expect **Backend API: Connected**.
Web listens on 8080 inside its container and uses `API_URL=http://api:5002`.
Only the web and API ports are published to the loopback interface. The
API shares the frontend network with web and uses `mongodb://mongo:27017`
on a separate internal network shared only with MongoDB. This local setup
requires no credentials and is intended for development with sample data.

Compose waits for the API process to be healthy. MongoDB may still be
starting, so retry readiness until it returns HTTP 200 and `{"ready":true}`.
Use `docker compose stop mongo` to check the 503 response described below.
Restart it with `docker compose start mongo` and retry readiness.
Use `docker compose down` to stop the stack and keep the named data volume.

## Check MongoDB connectivity

Only the API reads `MONGO_URI` and `MONGO_DBNAME`. Outside Compose these
default to `mongodb://127.0.0.1:27017` and `runitback`. Set overrides before
starting the API. A local Python process cannot use Compose's internal
`mongo` hostname. For a full stack use Compose or run MongoDB separately.

`GET /api/health` reports process liveness. `GET /api/ready` pings the
configured database with a 1.5-second client timeout. During an outage
expect 503 and `{"ready":false}`. The page shows **Backend API: Connected**
and **Database: Unavailable** during that outage. Refresh after recovery
to see **Database: Ready**. An unreachable API or inconclusive readiness
response leaves the database status **Unknown**.
Run `.venv/bin/python -m pytest api/tests/test_ready.py`
from the root in the combined environment to test failure and recovery.

## Check web liveness

`GET /health` on port 5001 returns HTTP 200 and `{"status":"ok"}` even
when the API is unavailable. The status page at `/` checks API connectivity.
Run `web/.venv/bin/python -m pytest web/tests/test_app.py` from the root.

## Check the API image alone

From the root, `docker build -t runitback-api:local api` builds the API.
Run `sh api/tests/check_image.sh` to build and test the non-root Gunicorn
server without networking. It checks HTTP 200 for liveness and HTTP 503
for readiness without a database. The test removes its container on exit.

## Check the web image alone

Run `docker build -t runitback-web:local web` from the root, then
`docker run --rm -p 127.0.0.1:5001:8080 runitback-web:local`.
Check `curl -i http://127.0.0.1:5001/health` from another terminal.
The standalone container has no API service at its default loopback address.

## Add a feature to either image

Each build copies its service directory recursively into `/app/api` or
`/app/web` after installing that service's requirements. Keep feature code
and assets inside the owning directory. A package such as
`api/features/bills/routes.py` can use `__init__.py` files in both package
directories and be imported as `api.features.bills.routes`. Register new
routes in the app factory. Copying a file alone does not register a route.

Add dependencies to the owning `requirements.txt`. Rebuild with
`docker compose up --build -d --wait` after changes. There are no source
bind mounts. Each service's `.dockerignore` excludes tests, virtual
environments, caches and common secret files. Other files within that
service can be included even if Git ignores them. Keep private files out
of the build context and configuration in environment variables.

Run `sh tests/check_build_context.sh` from the root to check a new module,
a nested package, JSON, templates, static files and dummy secret exclusions in
both images using temporary sample directories.

## Test the Compose stack

With ports 5001 and 5002 free, run `sh tests/check_compose.sh` from the
root with Python 3 available. The script pins the base Compose file, ignores
local overrides and checks the database target and project volume before
starting services or enabling cleanup. It checks the web page and verifies
that web can reach the API but cannot open MongoDB's port. It writes a
sample document through the API's PyMongo connection, stops and recreates
MongoDB, and checks readiness, liveness and persistence. It removes its own
test containers, volume and local Compose images on exit.

## Run the Flask apps without Docker

Use Python 3.12 and two terminals. Start each in the repository root.
These commands use a Unix-compatible shell on macOS or Linux.

### Terminal 1 — API

```sh
python3 -m venv api/.venv
api/.venv/bin/python -m pip install -r api/requirements.txt
api/.venv/bin/python -m api.app
```

Open [the health endpoint](http://127.0.0.1:5002/api/health). Expect HTTP 200
and `{"status":"ok"}`.

### Terminal 2 — web app

```sh
python3 -m venv web/.venv
web/.venv/bin/python -m pip install -r web/requirements.txt
web/.venv/bin/python -m web.app
```

After installation, rerun only the last command in each terminal. Start
both modules from the repository root so package imports work as in Docker.

## Check the connection

1. Open [RunItBack](http://127.0.0.1:5001/). Expect **Backend API: Connected**
   and a new `GET /api/health` with status 200 in terminal 1.
2. Press Control+C in terminal 1 only. Refresh the web page. Expect
   **Backend API: Unavailable**. Terminal 2 should still be running.
3. Run `api/.venv/bin/python -m api.app` again in terminal 1. Refresh the web page. Expect
   **Backend API: Connected** and another request in the API log.
4. Press Control+C in both terminals to stop the servers.

## Change the API address

The web app reads `API_URL` at startup and defaults to `http://127.0.0.1:5002`.
Set it to the API base URL. The web app checks `/api/health`, then
`/api/ready` if connected. A trailing slash is optional. To try a different
port, stop both servers, then run these commands from the repository root
in their respective terminals.

- In terminal 1 run `api/.venv/bin/python -m flask --app api.app run --port 5082`
- In terminal 2 run `API_URL=http://127.0.0.1:5082/ web/.venv/bin/python -m web.app`

Refresh the web page and check the request in the API log. The override
applies only to that command. Use the original startup commands to restore the defaults.

## Run the tests

The API needs PyMongo and the web app needs Requests. Install both sets
in a combined Python 3.12 environment for root discovery. The tests need no
running services. Compose configuration tests use the Docker Compose CLI
without starting containers and skip if Docker is absent.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r api/requirements.txt -r web/requirements.txt
.venv/bin/python -m coverage run --source=api,web --omit='*/tests/*,*/.venv/*' -m pytest
.venv/bin/python -m coverage report -m
```

After installing each subsystem environment as described above, check
the 80% threshold independently from the root.

```sh
api/.venv/bin/python -m coverage run --source=api --omit='*/tests/*,*/.venv/*' -m pytest api
api/.venv/bin/python -m coverage report -m --fail-under=80
web/.venv/bin/python -m coverage run --source=web --omit='*/tests/*,*/.venv/*' -m pytest web
web/.venv/bin/python -m coverage report -m --fail-under=80
```

Inside either subsystem, `.venv/bin/python -m pytest tests` runs that suite. Web tests simulate responses and check the exact URL
requested. Use the browser steps above to check the live connection.
