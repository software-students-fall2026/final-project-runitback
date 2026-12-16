# RunItBack web

Mihir wrote this guide before the parts were combined. The invitation handler
is now in `group_pages.py` and the account adapter is in `account_client.py`,
so read those two sections as the contracts they follow. Keep
`WEB_DEPLOY_ENABLED=false` for now. The workflow tests the web image without an
API, so `/ready` returns 503 there and an enabled deployment would stop.

## Local accounts for Yash and Linh

From the repository root, use Python 3.12 in a Unix shell or Git Bash.

```sh
python3.12 -m venv .venv
source .venv/bin/activate || source .venv/Scripts/activate
python -m pip install -r web/requirements-dev.txt
python -m web.tests.preview
```

On Windows use `py -3.12 -m venv .venv` for the first command. Visit [login](http://127.0.0.1:5180/login) in two separate browser profiles. Use only these public, synthetic credentials. Restarting the preview restores both accounts and discards changes. No database or environment file is needed.

| Username | Demo password | Stable user ID |
| --- | --- | --- |
| member | Local-member-only! | demo-member |
| outsider | Local-outsider-only! | demo-outsider |

These names confer no permissions. Yash should associate only `demo-member` with his synthetic group and verify the outsider is denied. Use [signup](http://127.0.0.1:5180/signup) for new accounts. The preview binds only to loopback. Only this test launcher permits HTTP cookies. Docker excludes it.

## Invitation continuation for Yash

1. In the invitation handler, store a non-secret opaque reference in `session["pending_invite"]` before redirecting to `/login` or `/signup`. Use 1–128 ASCII letters, digits, underscores or hyphens. Keep bearer codes and destinations server-side. Flask signs cookies but does not encrypt their contents.
2. Failed authentication keeps this reference. Success replaces the prior session, sets `user_id` and `session_id`, and redirects to `GET /invite/resume` for valid references or `/account` otherwise. Logout clears the reference.
3. Register that GET route on the same Flask app. Apply `web.auth.login_required`, consume `session.pop("pending_invite", None)` and read `session["user_id"]`. Handle missing, expired and unauthorized references. Verify the reference against server state and use a CSRF-protected POST for any membership change. Authentication never grants membership.

See `tests/test_integration.py` for a test-only receiver. The deployed app has no invitation route until Yash supplies it.

## Account boundary for Brian

Inject a web-side adapter into `web.app.create_app(accounts=adapter)`. The Python interface in `web.auth.AccountService` leaves HTTP routes, payloads and MongoDB ownership open. No adapter means 503 for readiness and credential submission.

- `ready()` must return boolean true only when account and session storage are usable. Set bounded timeouts on all calls and translate dependency failures to `AccountUnavailable` for HTTP 503.
- `register(username, password)` returns a nonempty string ID or None for a duplicate. Enforce atomic uniqueness upstream. `authenticate` returns the same ID or None for invalid credentials. Usernames arrive trimmed and lowercased. Preserve password whitespace. Do not log credentials or return hashes.
- `issue_session(user_id)` returns a fresh opaque token. `valid_session(user_id, token)` must check ownership, expiry and revocation across workers. `revoke_session(token)` must be idempotent. The signed browser cookie has an eight-hour maximum signature age. Enforce expiry in the backing service too.
- Before launch, agree on credential hashing ownership, shared rate limits, API transport, retry behavior and the production factory wiring. The test adapter uses Werkzeug scrypt. Do not use it for real accounts.

## Web deployment for Mihir and Theo

Run `python -m pytest web/tests` and `docker build -t runitback-web:local web`. To check the unconfigured image use `docker run --rm -p 127.0.0.1:8080:8080 -e SECRET_KEY="$(openssl rand -hex 32)" runitback-web:local`. Expect 200 on `/health` and 503 on `/ready` without integration. Use HTTPS for authentication with production cookies.

Use the existing DigitalOcean App Platform web service at the app root, separate from Theo’s API. Set Docker Hub registry to the namespace, repository to the image name, tag to a known release, HTTP port 8080 and readiness path `/ready`. Keep the image tag-based with automatic redeploy disabled. Set a stable random encrypted runtime `SECRET_KEY` shared by workers. See [dummy settings](env.example). The Dockerfile defaults to `PORT=8080`. A private image also requires a separate read-only pull credential in DigitalOcean.

In GitHub Actions use repository variable `WEB_DEPLOY_ENABLED=false`. In the `production` environment add variables `DOCKERHUB_REPOSITORY` (namespace/image), `DO_APP_ID` (UUID), `DO_SERVICE_NAME` (web service name) and secrets `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` (image push), `DIGITALOCEAN_ACCESS_TOKEN` (read and update the existing app). Restrict deployment to main. GitHub supplies its own token. Never paste credentials into transcripts.

Only enable delivery after API integration and a ready CI smoke environment. The tested image must return HTTP 200 with JSON `{"ready":true}` before a main push can publish the commit SHA tag. Keep prior SHA tags immutable. The workflow verifies the active deployment and HTTPS readiness. No production credentials go to PR jobs.

**Rollback.** Set `WEB_DEPLOY_ENABLED=false`, stop any in-flight web deployment and record its SHA. In App Platform change only the web component’s image tag to the previous verified SHA, preserving encrypted settings and the API service. Redeploy and verify active tag, HTTPS health, readiness and a disposable login/logout. Keep delivery disabled until a reviewed fix passes. Do not rewrite Git history or roll back shared database data.

### Recovery behavior

If registration succeeds but session issuance fails, use login after recovery. If logout cannot confirm revocation, the local identity is removed and this browser retries revocation on the next credential submission. A previously copied cookie may remain usable until the service invalidates or expires it. Enforce bounded expiry upstream. Protected form submissions require the session’s `csrf_token` field. A browser history replay can restore a signed invitation reference, so Yash’s backend must redeem it atomically and reject replays.
