# RunItBack

[![API CI](https://github.com/software-students-fall2026/final-project-runitback/actions/workflows/api.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-runitback/actions/workflows/api.yml)
[![Web CI/CD](https://github.com/software-students-fall2026/final-project-runitback/actions/workflows/web-ci-cd.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-runitback/actions/workflows/web-ci-cd.yml)

RunItBack helps groups split shared bills, see who owes whom and record
repayments. The Flask web app calls the Flask API over HTTP. Only the API
connects to MongoDB.

[Quick start](#start-all-three-services) · [Team report](ai/report.md) · [API contract](API.md) · [Dinner example](tests/dinner.json)

**Docker Hub** · [API image](https://hub.docker.com/r/yash9798/runitback-api) · [Web image](https://hub.docker.com/r/yash9798/runitback-web)

**Team** · [Brian Dai](https://github.com/BrianDai22),
[Mihir Ganesan](https://github.com/mihirgan06),
[Theo Goldstine](https://github.com/theoegoldstine),
[Yash Pandya](https://github.com/yash-pandya9798) and
[Linh Tran](https://github.com/katiettran).

## Split a bill

Open a group’s **Expenses**, enter a description and amount, then save.
The default split is equal. You can change the payer, date and participants
or split by exact amounts, percentages or shares. Splitting $10 among three
people gives $3.34, $3.33 and $3.33. The lowest user ID gets the extra cent
regardless of selection order.

If you retry a confirmed repayment after the other person leaves, you may
see a permission error. Check repayment history before trying again.
The original confirmation still counts toward the balance.

## Manage groups

Sign in and open **Your groups**.

- **Create** a group and share its invite link. The invite is kept through
  signup or login, and nobody joins until they confirm.
- **Rename** a group. Any member can.
- **Remove** a member as the owner, or **leave** as a member. That person needs
  a $0 balance and no pending payments. A removal changes the invite code.
- **Delete** a group as the owner. Everyone needs a $0 balance with no pending
  payments. This permanently deletes the group's bills and payments too.

The owner cannot leave a group.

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

The local dashboard uses the signed-in member’s session. Spending excludes undone bills.

## Start all three services

Use Docker Desktop with Linux containers on Windows or macOS, or Docker
Engine with the Compose plugin on Linux. Compose configures all three
services locally. No `.env` file, database import or cloud account is
required. The Dinner walkthrough below is optional.

With ports 5001 and 5002 free, run these commands from the repository root
in a terminal (PowerShell on Windows).

```sh
docker compose up --build -d --wait
docker compose ps
```

Open [API readiness](http://127.0.0.1:5002/api/ready) and check that
`ready` is `true`.

Open [RunItBack](http://127.0.0.1:5001/). Use three separate browser profiles
or log out between signups. Register three local test accounts. For example,
use `brian`, `mihir` and `theo` and choose your own test passwords. Then run
this in the repository root, substituting the three registered usernames.

```sh
docker compose exec api python -m api.seed_group brian mihir theo
```

Open **Your groups** and find **Dinner**. The first account owns the seeded group.
Running the same command with the same users in the same order reuses it.
The seed command only works when local seeding is enabled. To try invitations
instead, create a group and open its invite link as each of the other accounts.

1. Have Brian add a $60 pizza and Mihir add a $30 cab under **Expenses**.
   Keep all three members selected with equal shares.
2. Under **Balances**, Theo owes $30 and Brian is owed $30. Mihir is settled.
3. As Theo, review and mark $30 sent. Simulate the payment with test data only.
   The balances stay unchanged until Brian confirms receipt.
4. Refresh Brian’s balances and confirm the receipt. Check all balances are
   $0, **Expenses** still lists both original bills, and **Insights** shows $90.

Web can only reach the API. MongoDB and the API share an internal network.
The local Compose project binds both HTTP ports to loopback. Its single-node
replica set uses a separate `mongo-rs-data` volume. It never migrates the old
standalone volume. The web container generates a random signing key at startup.
Restarting it signs local users out. Keep local HTTP and seeding disabled on
any public host. Run `docker compose down` to stop while retaining the data.

For a disposable full-stack test, first free ports 5001 and 5002 and run
`sh tests/check_compose.sh`. The script uses its own project and volume and
tears them down after checking startup, database recovery and settlement.

## Check MongoDB connectivity

Only the API reads `MONGO_URI` and `MONGO_DBNAME`. Outside Compose these
default to `mongodb://127.0.0.1:27017` and `runitback`. Set overrides before
starting the API. A local Python process cannot use Compose's internal
`mongo` hostname. For expense and repayment transactions use Compose or another replica set.

`GET /api/health` reports process liveness. `GET /api/ready` makes a snapshot
read from the configured database with a 1.5-second client timeout. During an
outage, or with a standalone MongoDB that cannot serve snapshots, expect 503 and `{"ready":false}`. The page shows **Backend API: Connected**
and **Database: Unavailable** during that outage. Refresh after recovery
to see **Database: Ready**. An unreachable API or inconclusive readiness
response leaves the database status **Unknown**.
Run `.venv/bin/python -m pytest api/tests/test_ready.py`
from the root in the combined environment to test failure and recovery.

## Check web liveness

`GET /health` on port 5001 returns HTTP 200 and `{"status":"ok"}` even
when the API is unavailable. The status page at `/status` checks API connectivity.
Run `web/.venv/bin/python -m pytest web/tests/test_app.py` from the root.

## Check the API image alone

From the root, `docker build -t runitback-api:local api` builds the API.
Run `sh api/tests/check_image.sh` to build and test the non-root Gunicorn
server without networking. It checks HTTP 200 for liveness and HTTP 503
for readiness without a database. The test removes its container on exit.

## Check the web image alone

Set a local signing key in the shell as shown below.
Run `docker build -t runitback-web:local web` from the root, then
`docker run --rm --env SECRET_KEY -p 127.0.0.1:5001:8080 runitback-web:local`.
Check `curl -i http://127.0.0.1:5001/health` from another terminal.
The standalone container has no API service at its default loopback address.

## Verify and release the web image

Run `sh tests/check_web_image.sh` from the root with Docker Compose supporting
`!reset`. The check builds the current images and starts MongoDB, the API and
web under a unique Compose project with no published ports. It checks login,
signup and readiness, stops the API to verify that web stays live while
readiness returns 503, then checks recovery. It removes its containers,
networks, disposable volume and local image tags.

## Publish and deploy

[API CI](.github/workflows/api.yml) and
[Web CI/CD](.github/workflows/web-ci-cd.yml) check every pull request to `main`
and every push to `main`. Each requires 80% unit coverage and tests the real
image. A pull request can never publish or deploy.

After a push to `main` passes, the [release workflow](.github/workflows/release.yml)
publishes the tested image to Docker Hub, tagged with the commit SHA and
`latest`. If the repository variable `DEPLOY_ENABLED` is `true`, it then
updates the DigitalOcean app and waits until `/ready` confirms that web, the
API and MongoDB work together. Releases run one at a time because both services
share one app. Each release deploys every image published for its commit and
fails unless both services still have the expected tags at the end.

| Repository setting          | Type     | Value                                          |
| --------------------------- | -------- | ---------------------------------------------- |
| `DOCKERHUB_USERNAME`        | Secret   | Docker Hub account that owns both images       |
| `DOCKERHUB_TOKEN`           | Secret   | Access token with read and write permission    |
| `DIGITALOCEAN_ACCESS_TOKEN` | Secret   | Token with `app:read` and `app:update`         |
| `DO_APP_ID`                 | Variable | ID from the app's DigitalOcean address         |
| `DEPLOY_ENABLED`            | Variable | `true` to deploy. Anything else only publishes |

### Create the app once

Both images need to be on Docker Hub first. Keep `DEPLOY_ENABLED` unset.

1. In DigitalOcean App Platform, create an app from the Docker Hub image
   `yash9798/runitback-web` with tag `latest`.
2. Open **Settings**, edit the **App Spec** and upload
   [deploy/app.yaml](deploy/app.yaml). It adds the API, which only web can reach.
3. Add these encrypted variables.
   - `MONGO_URI` on `api`: the connection string of a MongoDB replica set, such
     as an Atlas cluster. Its user needs `readWrite` on `runitback` only.
   - `SECRET_KEY` on `web`: the output of `openssl rand -hex 32`. Changing it
     signs everyone out.
4. Open `/ready` on the app's address and expect `{"ready":true}`.
5. Set `DO_APP_ID`, then `DEPLOY_ENABLED`, in the GitHub repository variables.

Never set `RUNITBACK_LOCAL_HTTP` or `RUNITBACK_LOCAL_SEED` on a public host.

### Roll back

Remove `DEPLOY_ENABLED` and let any running release finish. In the app spec,
change the image tag of the affected service to the SHA of an earlier commit.
Check `/ready` and sign in. Enable deployment again once the fix is on `main`.
A rollback does not change stored data. The
[optional offline verifier](tools/web_release/README.md) compares written
release evidence only.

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
MongoDB, and checks readiness, liveness and persistence. It also checks
stale expense edits, repeated Undo, concurrent repayments, expense rollback, confirmation and spending in a
fresh database. It removes its own test containers, volume and local Compose
images on exit.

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
export SECRET_KEY="$(web/.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export RUNITBACK_LOCAL_HTTP=1
web/.venv/bin/python -m web.app
```

In a new web terminal, repeat both exports before starting the app. Start
both modules from the repository root so package imports work as in Docker.

## Check the connection

1. Open [the status page](http://127.0.0.1:5001/status). Expect **Backend API: Connected**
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
