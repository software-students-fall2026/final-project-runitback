# Mihir Ganesan’s web decisions

## December 15, 2026 — Scope and authentication

Mihir rejected independent invitation CRUD and extra profile features. Yash owns invitations and authorization. Preserve only an opaque continuation reference across signup and login, then redirect to a fixed local endpoint. This avoids taking arbitrary redirect URLs or putting bearer codes in signed, readable cookies. Confirm the handoff with Yash.

Mihir approved isolated Flask development while Brian settles API ownership. Use an injected account service and test-only in-memory credentials. A direct MongoDB client would duplicate Brian’s work. Production must fail closed without an adapter. Use Werkzeug scrypt for the synthetic implementation to avoid an extra Argon2 dependency. Brian must confirm credential ownership before integration.

## December 15, 2026 — Independent work

Mihir approved separate implementation, test, deployment and defensive review roles. The parent transcript showed built-in subagent replies but did not demonstrate recording of their individual work. Codex CLI sessions produced separate official files and captured denied permission checks. Use those sessions for proposals with no project file access. The supervising Codex session reviews and applies changes. Keep this record separate until Brian’s shared log can be integrated.

## December 15, 2026 — Review corrections and release gates

The test engineer expected 401 for a short password at login. The implementation returned 400. The independent reviewer agreed with the test. Use a generic 401 at login and retain detailed validation for signup. The reviewer also identified stale signed cookies after logout. Instead of trusting a user ID alone, the web layer now requires session issue, validation and revocation through the provisional account interface. The synthetic implementation runs only in tests. Run the same tests against Brian’s production adapter when available.

The deployment proposal checked process health. The reviewer pointed out that this would pass even if every login returned 503. The coordinator added a readiness gate and a main revision check. Keep WEB_DEPLOY_ENABLED unset until integration. Coordinate rate limiting, session expiry across workers and image tag immutability before release. The production environment needs DOCKERHUB_REPOSITORY, DO_APP_ID and DO_SERVICE_NAME variables, human-provided Docker Hub and DigitalOcean credentials in Actions secrets, and an HTTPS service with a stable runtime SECRET_KEY. The web service must be served at the application root.
