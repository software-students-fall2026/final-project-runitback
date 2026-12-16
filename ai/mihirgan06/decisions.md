# Mihir Ganesan’s web decisions

## December 15, 2026 — Personal verification and integration boundary

Mihir Ganesan personally tested [PR #2](https://github.com/software-students-fall2026/final-project-runitback/pull/2) in the local browser preview using temporary account storage. He confirmed all seven checks passed. Signup succeeded and signed him in automatically. Logout worked. Login rejected an incorrect password and accepted valid credentials. Signup rejected both duplicate usernames and mismatched password confirmation.

Mihir authorized recording these results separately from automated tests and posting the [AI-generated review of Brian’s setup](https://github.com/software-students-fall2026/final-project-runitback/pull/1#pullrequestreview-6364307250) under his supervision. He did not report testing persistent accounts, group access or a deployed environment.

For release preparation, Codex proposed checking the account service on each readiness request. Checking only whether an adapter exists could let an unreachable service pass. Keep deployment gated pending Brian’s API contract and a working production dependency check.

## December 15, 2026 — Scope and authentication

Mihir rejected independent invitation CRUD and extra profile features. Yash owns invitations and authorization. Preserve only an opaque continuation reference across signup and login, then redirect to a fixed local endpoint. This avoids taking arbitrary redirect URLs or putting bearer codes in signed, readable cookies. Confirm the handoff with Yash.

Mihir approved isolated Flask development while Brian settles API ownership. Use an injected account service and test-only in-memory credentials. A direct MongoDB client would duplicate Brian’s work. Production must fail closed without an adapter. Use Werkzeug scrypt for the synthetic implementation to avoid an extra Argon2 dependency. Brian must confirm credential ownership before integration.

## December 15, 2026 — Independent work

Mihir approved separate implementation, test, deployment and defensive review roles. The parent transcript showed built-in subagent replies but did not demonstrate recording of their individual work. Codex CLI sessions produced separate official files and captured denied permission checks. Use those sessions for proposals with no project file access. The supervising Codex session reviews and applies changes. Keep this record separate until Brian’s shared log can be integrated.

## December 15, 2026 — Review corrections and release gates

The test engineer expected 401 for a short password at login. The implementation returned 400. The independent reviewer agreed with the test. Use a generic 401 at login and retain detailed validation for signup. The reviewer also identified stale signed cookies after logout. Instead of trusting a user ID alone, the web layer now requires session issue, validation and revocation through the provisional account interface. The synthetic implementation runs only in tests. Run the same tests against Brian’s production adapter when available.

The deployment proposal checked process health. The reviewer pointed out that this would pass even if every login returned 503. The coordinator added a readiness gate and a main revision check. Keep WEB_DEPLOY_ENABLED unset until integration. Coordinate rate limiting, session expiry across workers and image tag immutability before release. The production environment needs DOCKERHUB_REPOSITORY, DO_APP_ID and DO_SERVICE_NAME variables, human-provided Docker Hub and DigitalOcean credentials in Actions secrets, and an HTTPS service with a stable runtime SECRET_KEY. The web service must be served at the application root.

## December 15, 2026 — Authentication recovery and web release checks

Mihir requested reproducible local users and a final independent review. Codex chose seeded, disposable users in a loopback-only launcher over shipping default accounts. The stable IDs let Yash set up group tests independently. A test-only receiver demonstrated the signup and login handoff without adding group routes to production.

The [independent review](../transcripts/mihirgan06/codex/01a27ce8-b213-75f3-9fd7-485fd24dbc42--feat-mihir-auth.jsonl) identified partial signup, logout during outages and blueprint-scoped failure handling. Codex added login recovery, retry of pending revocation on the next credential submission, and protection for other Flask views using the login decorator. A disconnected browser cannot guarantee revocation. The shared service must enforce token expiry and reliable invalidation.

Codex pinned the web actions to verified Node 24 revisions, added a second app-spec comparison before a deployment update and documented manual rollback. A second read narrows the race but cannot serialize independent operators. Keep releases disabled until the production adapter and CI dependency are available. The local Docker readiness check correctly returned 503.

Brian’s setup PR #1 still owns the proposed shared decision log. These personal entries remain separate pending integration, to avoid a competing file on the current base.
