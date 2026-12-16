# RunItBack API contracts

The web app calls the Flask API over HTTP. This branch implements the two
probes and account routes. Group routes remain proposed contracts. Use [the shared example](tests/dinner.json) as mock
data until the owners implement them. It contains no credentials.

## Running endpoints

| GET | Success | When MongoDB is down |
| --- | --- | --- |
| `/api/health` | 200 `{"status":"ok"}` | Same response |
| `/api/ready` | 200 `{"ready":true}` | 503 `{"ready":false}` |

Readiness pings MongoDB on every request. It does not verify collections,
indexes or account availability. In an API request, use
`current_app.extensions["mongo"]` for the configured PyMongo database.
Each Flask app owns one client. Only the API accesses MongoDB.

## Shared rules for feature routes

- All paths below start with `/api`. Use JSON and integer USD cents.
  Store references as MongoDB ObjectIds. Return 24-character hexadecimal
  strings and map MongoDB `_id` to JSON `id`. Use UTC timestamps ending in
  `Z` and `YYYY-MM-DD` for expense dates.
- For protected routes the web adapter sends the session token in
  `Authorization: Bearer <session_id>`. The API verifies it and derives the
  acting user before checking membership and permissions. A payer can differ
  from the creator. A request body cannot establish the actor's identity.
- Return 201 for creation, 200 for reads and updates, and 204 with no body
  for deletion. Return an object for a resource and a JSON array for a list.
  Feature errors use e.g. `{"error":"invalid_amount"}`. Use 400 for invalid
  input, 401 for absent or invalid authentication, 403 for denied actions,
  404 for missing records, 409 for conflicts and 503 for dependency outages.

## Accounts and sessions — Mihir

Mihir owns registration, login, session issuance, validation, revocation,
the web adapter and the account UI. Keep those routes in his feature branch.
His API code can use `current_app.extensions["mongo"]["users"]`. He owns the
unique index and the storage model for revocable sessions. No account data
or indexes are created at API startup.

| Stored users field | BSON type | Rule |
| --- | --- | --- |
| `_id` | ObjectId | Generated once. Other collections reference this ID. |
| `username` | string | Trim ASCII input and lowercase it. Require 3–32 characters matching `[a-z0-9_]` and a unique index on the normalized value. |
| `password_hash` | string | Store only the password hash. Exclude it from every response. |
| `created_at` | UTC date | Set by the API at registration. |

A public user reference contains only `id` and `username`. Match the forms
in [PR #2](https://github.com/software-students-fall2026/final-project-runitback/pull/2).
The form checks password confirmation. The API independently validates the
username and password length (12–128 characters). Never persist the plaintext
or confirmation.

| Method and path | Input | Success | Expected failure |
| --- | --- | --- | --- |
| POST `/auth/register` | JSON `username`, `password` | 201 with `user_id`, `session_id` | 400 invalid input, 409 duplicate username |
| POST `/auth/login` | Same fields | 200 with `user_id`, `session_id` | 401 invalid credentials |
| GET `/auth/session` | Bearer token | 200 with `user_id` | 401 invalid, expired or revoked |
| POST `/auth/logout` | Bearer token | 204 after revocation, including retries | 503 if revocation cannot be confirmed |

### Using the account API

POST `{"username":"Test_1","password":"dummy password"}` as JSON to
`/api/auth/register` or `/api/auth/login`. Keep the returned `session_id`
private. Send it as `Authorization: Bearer <session_id>` on
`GET /api/auth/session` and `POST /api/auth/logout`. Each login issues a
separate token. Logout revokes only the supplied token.

Sessions expire after 24 hours. MongoDB stores the SHA-256 digest as the
session key and removes expired records via a TTL index. The API checks
expiry on every lookup. If session creation fails after registration,
try logging in when service resumes.

### Protecting a feature route

Call `require_session()` from `api/accounts.py` before reading the request. It
returns the signed-in user's ObjectId. Otherwise, it ends the request with 401
`invalid_session` or 503 `account_unavailable`, in any blueprint. Blueprint
factories can take it directly, such as `create_expense_blueprint(require_session)`.
Each feature still checks membership, ownership and permissions.

Proposed mapping to PR #2's `AccountService`: `register` and `authenticate`
return the user ID or `None` for a duplicate or bad credentials respectively.
The successful exchange issues the session. If retaining `issue_session(user_id)`,
consume that exchange's token once within the same request for the matching
user. Never mint a session from a supplied ID alone or share pending tokens
across requests. `valid_session` checks the returned ID and `revoke_session`
calls logout. Translate outages to `AccountUnavailable`. Keep the web
`ready()` check specific to account availability. Mihir can adjust the
adapter internally while retaining the shared HTTP contract.

## Group features

| Owner | Method and path | Input or result |
| --- | --- | --- |
| Yash | POST / GET `/groups` | Create with `name` or list the actor's groups |
| Yash | GET / PATCH / DELETE `/groups/{id}` | Read, rename with `name` or delete as owner |
| Yash | POST `/groups/join` | `invite_code` returns the joined group |
| Brian | POST / GET `/groups/{id}/expenses` | Create from the example request or list saved expenses |
| Brian | PATCH / DELETE `/expenses/{id}` | Creator only. Recalculate allocations when amount or split changes. |
| Theo | GET `/groups/{id}/balances` | Array of `user_id`, `balance_cents`. Positive means owed money. |
| Theo | POST / GET `/groups/{id}/repayments` | Record `payer_id`, `recipient_id`, `amount_cents` or list payments |
| Theo | POST `/repayments/{id}/confirm` | Recipient confirms once. Repeating returns the same confirmed payment. |
| Linh | GET `/groups/{id}/insights` | Optional `month=YYYY-MM` or `year=YYYY`, neither for all time. Return `total_cents` and `expense_count`. |

Each collection uses `_id` and `created_at`. Store group names, `owner_id`,
`member_ids` and `invite_code` on groups. On expenses keep `group_id`,
`creator_id`, the input fields and final allocations together. Set
`updated_at` on edits. For equal splits use ascending user ID to break
remainder ties. Specify other split inputs with the expense feature.

Repayments store `group_id`, both party IDs, `amount_cents`, `status`
(`pending` or `confirmed`) and nullable `confirmed_at`. Payers may record a
pending payment. Only the recipient can confirm it. Derive balances from
saved allocations and confirmed payments. Insights use expense dates and
amounts only. The example shows the balance after one confirmed payment.

Run `python -m pytest tests/test_contracts.py` from the root. These tests
check example consistency. Each feature owner still needs endpoint tests.
