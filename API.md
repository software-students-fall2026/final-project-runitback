# RunItBack API contracts

The web app calls the Flask API over HTTP. The integration factory registers
accounts, group list and detail reads, expenses, balances, repayments and
Insights. Group mutations and invitations remain proposed. The [shared example](tests/dinner.json)
contains no credentials. The local group seed is documented in the README.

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
  Store document IDs and references as BSON ObjectIds. Convert incoming IDs
  before querying, including group filters for expenses, balances and insights.
  Return IDs as lowercase 24-character hexadecimal strings and map MongoDB
  `_id` to JSON `id`. Use UTC timestamps ending in `Z` and `YYYY-MM-DD` for expense dates.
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
the web adapter and the account UI. This branch registers his account blueprint.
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

Mapping to PR #2's `AccountService`: `register` and `authenticate`
return the user ID or `None` for a duplicate or bad credentials respectively.
The successful exchange issues the session. If retaining `issue_session(user_id)`,
consume that exchange's token once within the same request for the matching
user. Never mint a session from a supplied ID alone or share pending tokens
across requests. `valid_session` checks the returned ID and `revoke_session`
calls logout. Translate outages to `AccountUnavailable`. Keep the web
`ready()` check specific to account availability. Mihir can adjust the
adapter internally while retaining the shared HTTP contract.

### Protecting a feature route

Call `require_session()` from `api/accounts.py` before reading the request. It
returns the signed-in user's ObjectId. Otherwise, it ends the request with 401
`invalid_session` or 503 `account_unavailable`, in any blueprint. The
app factory passes it to each feature blueprint.
Each feature still checks membership, ownership and permissions.

## Group features

| Owner | Method and path | Input or result |
| --- | --- | --- |
| Yash | GET `/groups` | List the actor's groups, newest first |
| Yash | GET `/groups/{id}` | Read the group and member names |
| Yash | POST `/groups` | Create with `name` |
| Yash | PATCH `/groups/{id}` | Any member renames with `name` |
| Yash | DELETE `/groups/{id}/members/{user_id}` | Owner removes a member, or a member leaves with their own ID. 204 |
| Yash | DELETE `/groups/{id}` | Owner deletes the group, its expenses and its repayments. 204 |
| Yash | POST `/groups/join` | `invite_code` returns the joined group |
| Brian | POST / GET `/groups/{id}/expenses` | Create from the example request or list saved expenses |
| Brian | PATCH / DELETE `/expenses/{id}` | Current member and creator only. Respect read-only history. Recalculate allocations when amount or split changes. |
| Theo | GET `/groups/{id}/balances` | Array of `user_id`, `balance_cents`. Positive means owed money. |
| Theo | POST / GET `/groups/{id}/repayments` | Record `payer_id`, `recipient_id`, `amount_cents` or list payments |
| Theo | POST `/repayments/{id}/confirm` | Recipient confirms once. Repeating returns the same confirmed payment. |
| Linh | GET `/groups/{id}/insights` | Optional `month=YYYY-MM` or `year=YYYY`, neither for all time. Return `total_cents` and `expense_count`. |

Each collection uses `_id` and `created_at`. Store group names, `owner_id`,
`member_ids` and `invite_code` on groups. On expenses keep `group_id`,
`creator_id`, the input fields and final allocations together. Set
`updated_at` on edits. For equal splits use ascending user ID to break
remainder ties. See the split inputs below.

### Using the group API

`api/groups.py` creates, lists, renames and joins groups. `api/group_access.py` reads one
group for its members. `web/group_pages.py` adds `/groups`, `/invite/<code>` and
`/invite/resume`.

A created, listed, renamed or joined group contains `id`, `name`, `owner_id`, `member_ids`, `members`,
`invite_code` and `created_at`. `members` lists public user references, so
pages can show names. Names have 1–60 characters. Codes have 10 uppercase
letters or digits and ignore case on input. Joining again changes nothing.
Errors are 400 `invalid_name` or `invalid_invite` and 404 `invite_not_found`.
Renaming a group you are not in returns 403 `forbidden`.

Opening an invite saves `pending_invite` in the web session. Signup and login
keep it and redirect to `/invite/resume`, where the user confirms joining.
The form submits the code it shows. If another tab has saved a newer invite, the
page returns 409 and joins neither group.

Run `RUNITBACK_LOCAL_SEED=1 python -m api.seed` to add the example's users and Dinner group to the
configured database. It prints their password and the invite code.
Run `MONGO_URI=... python -m tests.check_groups` to verify stored BSON types.

Repayments store `group_id`, both party IDs, `amount_cents`, `status`
(`pending` or `confirmed`) and nullable `confirmed_at`. Payers may record a
pending payment. Only the recipient can confirm it. Derive balances from
saved allocations and confirmed payments. Insights use expense dates and
amounts only. The example shows the balance after one confirmed payment.

Run `python -m pytest tests/test_contracts.py` from the root to check example
consistency. Run `sh tests/check_compose.sh` for the seeded group and settlement.

### Proposed Insights additions — pending team review


The additive implementation currently returns `group_spending_cents`,
`personal_share_cents`, `amount_paid_cents`, `largest_expense`,
`spending_over_time`, and `paid_by_member` alongside the two published fields.
Month filters use daily spending buckets; Year and All time use monthly buckets.
These fields require team review before they become a settled shared contract.

## Expense split inputs

Use positive integer `amount_cents` and a nonempty `participant_ids` list of
distinct lowercase 24-character hexadecimal user IDs. Omit excluded users,
including the payer if they do not share the expense. The caller checks
group membership.

For `split_type: "equal"`, omit `split_values`. Divide the cents evenly and
assign leftover cents in ascending ID order. Each allocation contains
`user_id` and `amount_cents`. Return one row per selected ID in ascending
order, including zero-cent allocations.

For custom splits, `split_values` maps every selected user ID to its integer
input. Missing or extra IDs are invalid. With `split_type: "exact"`, use
nonnegative cents totaling the expense amount.

With `split_type: "percentage"`, use nonnegative basis points totaling
10,000 (50% is 5,000). Take each whole-cent portion first, then award the
remaining cents in descending order of fractional remainder. Break ties
by ascending ID. For 7 cents at 20%, 30% and 50%, the result is 1, 2 and 4.

With `split_type: "shares"`, use positive integer weights. Divide each
weight by the sum of all weights and apply the same largest-remainder rule.
Weights of 2, 1 and 1 split 1,000 cents into 500, 250 and 250.

On edits, recompute from the updated inputs and replace the old allocations
together with the inputs. Never adjust individual saved rows by the difference.
Run `python -m pytest api/tests/test_splits.py` from the repository root to
check the calculation against the dinner example. The expense routes use the saved allocations.

## Validating an expense

Use `validate_expense_request(data)` in `api/expenses.py` for a complete
expense input like `expense_request` in the dinner example. Require all six
fields. Only custom splits also accept `split_values`. Trim the description
and reject blank text. Require a real calendar date in `YYYY-MM-DD` format
and a payer ID in the same format as participant IDs. Amounts and individual
weights must fit signed 64-bit BSON integers.

The function returns fresh fields with calculated allocations. It raises
`ValueError` with an error code on invalid input. Clients cannot supply
allocations, creator, group, timestamps or extra fields. The caller still
needs to authenticate the actor and check group membership, including the
payer and participants. This helper does not expose a route.

## Returning a saved expense

`serialize_expense(document)` maps MongoDB `_id` to `id` and converts
ObjectId references to strings, including participant and allocation IDs.
The keys of `split_values` remain strings because BSON field names are
strings. Use the saved allocations when reading an expense.

The dinner example shows the public expense fields without audit timestamps.
When present, `created_at` and `updated_at` are UTC timestamps ending in
`Z`. The separate `expense_date` stays a calendar date for insights.

## Expense persistence

New expenses start at `version: 1`. The server sets the group, creator,
creation time and version. The input excludes these fields. Stored payer,
participant and allocation references are ObjectIds.

The web form sends an optional `Idempotency-Key` header on POST with 32
lowercase hexadecimal characters. Reuse the key for the same submission.
Generate a new key for each intentional purchase. Malformed keys return
400 `invalid_submission_key`. The API keeps `submission_key` internal.
A partial unique index on `(group_id, creator_id, submission_key)` applies
only to documents with a key. Unkeyed clients have no replay protection.

A keyed POST checks that the index exists before inserting. Index setup
failure returns 503 without inserting. Reusing a stored key returns 409
`submission_key_reused`, even for different valid data. Reload history.
Edits and Undo retain the key. Replaying a deleted purchase also returns
409. A new intentional purchase needs a new key.

Each expense mutation makes one insert, update or delete attempt. If that
write is unacknowledged or otherwise uncertain, the API returns
503 `expense_reload_required`. Reload the group expenses before taking
further action. Never replay the request automatically. A known write conflict returns 409. If the commit result is uncertain,
reload history before deciding whether to try again.

List only the requested group's expenses, newest expense date first, then
descending ID. Preserve all saved allocations even when a participant is
no longer a group member.

An edit supplies the positive integer `expected_version` from the displayed
expense separately from the editable fields. The handler must pass the
server-loaded document and authenticated actor to the store. Missing or
invalid versions return 400 `invalid_version`. A different creator receives
403 `forbidden`. An outdated version or lost match returns 409
`expense_conflict`. Reload before editing again. On success one conditional
update saves the edited fields, allocations, update time and next version.
Switching to a different custom split requires its new values.

### Undo and active expense queries

Undo uses the existing DELETE endpoint with the creator's session and the
`expected_version` returned when the bill was added. Never fetch a newer
version to override a stale Undo. Success returns 204. A stale version or
lost conditional match returns 409. A subsequent DELETE or PATCH of an
already deleted bill returns 404. Reload after an uncertain write.

One conditional replacement keeps only `_id`, `group_id`, `creator_id`,
`submission_key` and `deleted: true`. The unique index keeps blocking late
submissions. No amount, date, participants, allocations or version remain.
Unkeyed bills have no key to reserve and are removed outright.

**Theo and Linh** must filter before reading any expense fields, counting
documents or summing amounts. After checking group access, start from
`api.expense_store.active_expense_query(group_id)` or its MongoDB equivalent.

```python
{"group_id": ObjectId(group_id), "deleted": {"$ne": True}}
```

- Theo, use active expenses for balances, simplified debts and departure
  checks. Keep confirmed repayments unchanged. Never add a reversal payment.
- Linh, apply this filter to all-time insights as well as month and year.
  Add date bounds to the same query. Both the total and count must exclude
  deleted records. A group with only deleted records has zero spending and
  zero expenses.
- Existing active bills have no `deleted` field. Matching only `false`
  would incorrectly exclude them. Keep former members' active bills.

Do not enable Undo in production until every reader applies this filter.
Every expense route requires authentication and membership.

Run `sh tests/check_compose.sh` for the expense lifecycle in a disposable
MongoDB stack, including a simulated timeout after a successful database write.

## Provisional group and expense access rules

Brian set these working rules pending team review. In MongoDB, group
`owner_id` is an ObjectId and `member_ids` is an array of ObjectIds including
the owner. Use current membership on every request. Ownership of a group
does not grant permission to change another creator's expense.

- Current members can list group history and create bills. The payer and
  all selected participants must be current members on creation or edit.
- Only the creator can edit or delete while still a member. If a saved
  payer or participant is no longer in the group, preserve the entire bill
  as read-only, including the description. Return 403 `expense_read_only`.
  Replacing a former participant in the request cannot bypass this check.
- The group feature must require a zero net balance and no pending
  repayments involving the departing member as sender or recipient before
  departure or removal. The expense handlers do not implement group removal.

The expense and repayment blueprints use the same authenticated ObjectId.
The API reads the request bearer through the accounts blueprint. The group
list returns only the caller’s groups. The group detail includes public member
names, IDs and the owner. It omits invitation codes.

Send `expected_version` in the JSON body of PATCH alongside changed fields.
DELETE takes a JSON body containing only `expected_version`. The handlers
load the group from the saved expense for both operations.

## Transactions and retries

This branch requires a MongoDB replica set for financial operations. Expense
mutations and repayment mutations update the affected group’s `ledger_version`
inside the same transaction as the write. Expense changes recheck membership
and roll back with 409 `pending_repayment` if they invalidate either side
of a pending payment. Unreadable ledger data aborts the expense transaction
and returns 503 `service_unavailable`.
Deleted bills are excluded from expenses, balances and Insights.
Expense history and Insights read membership and bills in one MongoDB snapshot,
then recheck current access outside it. If the reader is no longer a member,
return 403. If the group is gone, return 404. Otherwise return only bills
visible at the initial check, even if the reader left and rejoined. A new
request checks access again and can see newer bills. A failed read returns 503.

For repayment creation, send a canonical lowercase UUID including hyphens
in `Idempotency-Key`. A replay by the same actor in the same group with
identical fields returns the original record. A different body with that key
returns 409. Expense submission keys retain their existing 32-hex format.
Only the recipient can confirm a pending payment or record a direct receipt.
An exact matching pending transfer must be reviewed by ID first. Do not
resubmit an uncertain write automatically. Reload history first.

For group removal or departure, load the group using
`MongoRepaymentStore.read_in_session` and check `departure_status` in the
same transaction as the membership change. Require zero net and no pending
payments in either direction. Advance `ledger_version` when changing membership.
`api/departures.py` does this for both. Joining advances the version too.
Renaming does not, because it changes no debts. Deletion
requires every balance to be zero and no pending payments. It returns the same
409 and 403 codes, and later requests for the group return 403 or 404.

Departures return 409 `unsettled_balance`, `pending_repayment`,
`owner_cannot_leave` or `group_conflict`, 403 `forbidden` and 404 `not_member`.
A removal replaces the invite code. Leaving keeps it.

## Balance calculation

Pass the group ID, its current member IDs and that group's saved expenses
and repayments to `calculate_balances` in `api/balances.py`. Supply each
stored record once. The function credits the expense payer, subtracts
each saved allocation, and credits confirmed repayment senders while
debiting their recipients. Pending payments have no effect. Positive means
owed money. Include current members with no activity and retain historical
parties. The result follows the dinner example in ascending user ID order.

The calculation has no database or HTTP dependencies. It does not perform
membership checks, approve departures, confirm payments or change spending.
