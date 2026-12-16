# Foundation integration

## Goal

Mount authentication on the team Flask app while preserving Brian’s home page and API connectivity check. No linked issue. This work is based locally on the reviewed auth snapshot b94f453. Only submit the incremental change against team main after the prerequisites land and the diff excludes earlier work.

## Agents used

GPT-6 Codex coordinated implementation and testing. An independent gpt-6.3-astra CLI session reviewed the supplied factory contracts with the read-only profile in [agents.md](agents.md). It made no tool calls and did not inspect the source.

## Supervision

On December 15, 2026, Mihir Ganesan froze the authentication review branch and separated foundation, persistence, invitation and deployment work. Codex chose a single registration function over copying the team factory or claiming another root route. The integration keeps one public entry point for Brian and reuses the existing auth blueprint internally. The host must provide its signing key and cookie policy before registration.

## Human verification

Pending for this milestone. Mihir’s prior browser verification covered the earlier authentication implementation only.

Automated checks passed locally. The web suite ran 136 tests with 100% statement coverage, Black passed nine files and Pylint scored 10/10. A separate temporary checkout ran Brian’s nine original API and web tests plus one compatibility check with his actual factory, a Flask test client for his API and a mocked HTTP connection. It confirmed both connectivity states, login and signup rendering, protected redirects, web liveness and 503 account readiness.

## Problems found

At Brian’s e54bf3e, both branches add web/app.py, web/requirements.txt and both web package markers. Brian owns the index route and his web app reads API_URL. The standalone auth app redirects from the same path. Preserve the team index and register authentication once using register_auth(app, accounts). Keep the standalone redirect isolated from the shared host.

Brian’s requirements add Requests. The existing auth image needs Gunicorn and Werkzeug. Both sets resolved together under Python 3.12. Brian’s direct script startup and the package import used by the web image need a shared launch convention before the final combined factory is wired. The API exposes only GET /api/health. That endpoint cannot establish account or session readiness.

## Transcripts

[Implementation and supervision](../transcripts/mihirgan06/codex/01a27cb8-2fda-7ab0-a425-081357b7f773--feat-mihir-foundation-integration.jsonl)

[Independent contract review](../transcripts/mihirgan06/codex/01a27cf2-be75-7210-8198-8b59dad5c64e--feat-mihir-foundation-integration.jsonl)
