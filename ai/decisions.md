# RunItBack decision log

Dates use New York time. The planning summary below is retrospective.

## December 12, 2026 — Brian's product decisions

These choices describe the intended MVP. They do not establish what has been built.

- **Shared bills on desktop and mobile.** Brian chose a recurring problem among
  friends over an entertainment app. A single flow from entering a bill to
  settling it demonstrates the database and deployed services. The first mockup
  looked phone-only, so the design must work on larger screens too.
- **Quick expense entry.** Default to the person entering the bill as payer and
  divide it equally across the group. Show exclusions, exact amounts,
  percentages and shares when someone changes the split. Showing all options
  immediately made everyday bills harder to enter.
- **Accounts and invitations.** Require a username, password and password
  confirmation at signup. This keeps authentication within class material and
  ties balances and permissions to individuals. Google and phone signup were
  considered. Invite links and short codes work in existing chats without
  collecting contact lists.
- **Editing rights.** Members may rename the group. Only the creator may edit
  or delete an expense. Only the group owner may remove members or delete the
  group. This lets members correct names while protecting others' entries and access.
- **Simplified balances.** Preserve the original bills and show net debts.
  If Brian owes Mihir $20 and Mihir owes Theo $20, Brian can pay Theo directly.
  This saves a transfer while keeping the expense history available for review.
- **Repayments.** Record payments made elsewhere. A payer may mark money sent,
  and a recipient may confirm directly. Only recipient confirmation changes
  balances, once, so a payer cannot clear a debt alone. In the $60 pizza and
  $30 cab example, Theo's $30 payment to Brian leaves spending at $90.
- **Group Insights.** Brian restored charts for Month, Year and All time using
  existing expenses. Categories added steps to entry. Dropping receipt photos,
  payment links, requests and notifications kept the scope manageable.

## December 12–13, 2026 — Brian's proposed team workflow

Brian proposed concrete responsibilities instead of workload percentages.
He offered to handle integration given his technical experience. The proposed
owners were Brian for shared setup, expenses, splits and integration, Mihir
for accounts and web deployment, Yash for groups and permissions, Theo for
balances, repayments and API deployment, and Linh for Insights and the README.

Shared examples would let teammates start in parallel while backend work was
pending. Test accounts with groups, expenses with Insights, and balances with
repayments. Start deployment workflows and documentation alongside features.

### Architecture proposal awaiting team agreement

A Flask/Jinja web app calling a separate Flask API with MongoDB and Docker
Compose would follow class examples and let the team test and deploy each
custom subsystem independently. The assignment requires MongoDB and at least
two custom subsystems. The framework choices, API fields, schema, rounding
rule, debt algorithm and foundation commit order remain open.

## December 15, 2026 — Team track

Brian confirmed that the whole team will follow the agentic variation.
The original standard track required less recording. The agentic variation
explicitly permits supervised implementation with evidence. Brian also
considered a mixed team. One track gives everyone the same recording,
supervision and review requirements and resolves the uncertainty about mixing tracks.

## December 15, 2026 — Brian's Codex workflow

Brian chose Codex because he has used OpenAI models since GPT-3 and prefers
working with OpenAI over Anthropic, even though he rates Anthropic's models
highly. He requested a short plan before implementation.
Each teammate supervises their own work instead of having Brian run agents
for the whole team. This keeps prompts, corrections and verification attributable
to the person responsible. No team-wide choice of AI product was reported.

Brian initially requested recording for one chat. A temporary watcher invoked
the course script for that session, but it could not demonstrate that Codex
ran the required hooks. Brian chose the official repository hooks instead and
approved Stop and SessionEnd. The watcher was stopped and its files preserved.
The next test on main recorded the completed reply with a Stop event under
BrianDai22. A later verification session on `brian/agentic-setup` recorded
a SessionEnd event at 9:42 p.m. New York time on December 15.

## December 15, 2026 — Brian's repository permissions

Brian chose to allow ordinary agent pushes instead of requiring a human for
every push. Command rules alone can miss force options after a remote name.
The pre-push hook checks the proposed history and rejects remote deletions
and updates it cannot verify as fast-forwards. A pre-rebase hook backs up
the Codex rules. Both hooks also apply to people using the repository hooks.

The project defines a workspace profile with explicit denials for environment
and credential files. Ignoring those files in Git alone would still let an
agent read them. Keeping the profile local to this project leaves unrelated
projects alone.

## December 15, 2026 — Brian's decision to keep global Codex settings unchanged

Brian chose to keep the RunItBack permission profile in the repository and
leave his global Codex settings unchanged. He considered changing the global
default to allow project profiles to take effect, but that could change
permissions for other projects and disrupt ongoing work in other threads.

The `runitback` profile blocked all seven dummy credential files when selected
explicitly in a separate sandbox. The working thread used `:workspace` and
could read all seven. We could not verify a way to switch just this thread
to `runitback`. A fresh verification session also used `:workspace` and
allowed all seven reads. Credential-file blocking remains unresolved.

## December 15, 2026 — Brian's transcript privacy changes

Brian authorized removing unrelated private context while preserving project
evidence. He chose to disable memory use and generation for RunItBack because
automatic memory injection had copied unrelated information into recordings.
Changing global settings would affect other projects. The official recording
hooks stay in place. The fresh verification session had no injected memory
summary and both project memory settings resolved to false.

The privacy check missed a shortened memory block that retained only the end
marker. It now checks both markers and distinguishes previously masked values
from new credential matches. Brian still reviews every outgoing version.
The recorder can restore private text when it saves an existing session again,
so each refreshed copy needs another review before staging.

## December 15, 2026 — Brian's simplified application structure

Brian approved a Flask/Jinja web app calling a separate Flask JSON API.
MongoDB will be the third subsystem in a later change. The course web
example combines rendering and database access. Separating them here gives
the team two independently testable Python applications and one place for
data access and financial rules.

Brian chose the course example's `create_app()` pattern and ordinary route
functions. Five people editing one file would create conflicts, so feature
owners can add plain Python modules as their features arrive. Blueprints,
a service directory and separate database wrappers would add structure
before the team needs it. Keep calculations independent of Flask so tests
can check cent totals and stable allocations by user ID. Use the README
for setup and one API reference when the shared contracts are introduced.

Brian limited the first change to a live connection check. The web app
requests `GET /api/health` on each page load with a two-second timeout.
A static success message could hide an outage. Stopping and restarting
the API lets a reviewer check failure and recovery without a database.
With one call there is no shared HTTP client module yet.

## December 15, 2026 — Brian's test discovery and API address decisions

Brian caught a failure when running the application tests together. Both
suites passed in their own directories, but importing `app` failed from the
repository root. Adding both directories to the search path exposed a second
collision between the two `test_app.py` files. Running pytest without paths
had reported success because it only discovered the five privacy tests.

Brian approved explicit imports from `api.app` and `web.app`, package markers
for both apps and test directories, and discovery of all three test suites.
This keeps the module names distinct for local and CI runs. Changing the
search path could load the wrong app. Running only from each subdirectory
would leave the root failure in place. Pytest's importlib mode could avoid
the test filename collision, but standard packages also make the app imports
and mock targets clear. Coverage is checked independently for each app.

Brian also chose an optional `API_URL` because a hardcoded loopback address
would point back to the web container when the API runs separately. Reading
it with Python's `os.getenv` at startup preserves the existing local default
without a settings module or extra dependency. Tests check the requested
health URL with and without an override. A local test on port 5082 verified
the override independently of Docker.

## December 16, 2026 UTC — Brian's PR #1 safeguards

Brian accepted Mihir's findings and requested three isolated changes.

- An approved fast-forward could go directly to main or master. Check the
  destination ref before the history and privacy checks. A reviewed commit
  still needs a pull request to reach either branch.
- Codex matches command prefixes by position. Cover the team's origin and
  upstream-tracking argument orders in the project rules and test them with
  the policy evaluator. Keep the hooks as independent checks because prefixes
  cannot cover arbitrary arguments. Global settings stay unchanged.
- A developer-only check missed memory delimiters in messages and tool
  results. Inspect nested records, retaining the stricter developer check.
  Matching every mention would also block legitimate test code and review
  discussion. Keep historical blob screening and human review of each version.

## December 15, 2026 — Shared contracts and account ownership

Brian and Mihir agreed that Mihir owns authentication end to end, including
registration, login, session endpoints and the web adapter. Brian owns the
shared MongoDB connection and integration. API.md maps the proposed requests
to Mihir's AccountService in PR #2. A shared JSON example gives the team
consistent IDs, allocations and balances while the routes are being built.
The example tests validate the data and leave feature behavior to its owners.

## December 15, 2026 — Brian's MongoDB readiness check

Brian kept MongoDB access in the API to avoid separate database clients
and permission rules in the web app. The Flask factory creates a lazy
PyMongo client following the course example's MONGO_URI and MONGO_DBNAME
configuration. A separate readiness probe detects outages and recovery
while preserving the existing health check. Since the two applications
now have different dependencies, combined tests install both sets.

## December 15, 2026 — Brian's web liveness check

Brian reused the /health handler from Mihir's PR #2 at b94f453. An API
outage should leave the web process healthy so it can report the outage.
The web test verifies that checking liveness makes no API request.

## December 15, 2026 — Brian's API container

Brian chose a separate image built from api/ so the API can be tested
and delivered independently. The image follows the Python and Gunicorn
pattern from Mihir's web Dockerfile. Its health check tests the process
even when MongoDB is down. The standalone test exercises this distinction.

## December 15, 2026 — Brian's web container

Brian reused Mihir's Python image, non-root user, Gunicorn command and
port 8080 from PR #2. A recursive copy supports the existing templates
and future auth files without requiring unfinished modules at build time.
Mihir owns the auth routes and adapter. Reconcile the status page with
his login redirect when integrating the two versions of the root route.

## December 15, 2026 — Brian's feature packaging review

Brian asked whether new modules would run from a clean checkout. In the
first local builds, the API copied only top-level Python files and web
listed individual modules and templates. Nested imports failed in both.
The reviewed Dockerfiles copy filtered service directories recursively.
The regression test checks imports, assets and dummy secret exclusions
without accessing real configuration. Dependencies install before the
source copy so code changes can reuse that layer.

## December 15, 2026 — Brian's local Compose integration

Brian approved Compose to start both apps and MongoDB together. Service
names avoid host-specific addresses. A named volume preserves development
data and a separate test project isolates the persistence check.

## December 15, 2026 — Brian's local startup instructions

Brian requested a clean installation check. Launching app.py inside its
directory broke package-qualified imports in a nested feature example.
Start both modules from the repository root to match Gunicorn and pytest.
This avoids adding custom search paths to teammate environments.

## December 16, 2026 — Brian's recovery test isolation

Theo found that a separate project name still allowed local overrides to
redirect writes and cleanup. Brian chose to pin the base file and validate
the resolved MongoDB target and project volume before startup or cleanup.

## December 16, 2026 — Brian's service networks

Publishing no MongoDB port still let web and MongoDB share a network.
Brian chose separate frontend and database networks. Only the API joins
both, keeping database access in one service without a new dependency.

## December 16, 2026 — Brian's reference checks

Katie identified the risk of querying BSON references with strings. Matching
strings alone allowed a malformed group ID in the shared example. Brian chose
to check canonical IDs and membership here. The feature branches will test
actual storage and queries once the writers and readers are available.

## December 16, 2026 — Brian's status page

Katie noted that a live API can report a database outage. Brian kept both
liveness probes independent and added the existing readiness check to the
page. Only a confirmed negative readiness response shows Unavailable.
A failed request or inconsistent response leaves database state Unknown.
## December 15, 2026 — Brian's expense calculations

Brian chose positive integer cents and unique participant IDs. Rejecting
duplicates before building a lookup prevents a repeated selection from
quietly disappearing. Group membership belongs to the calling feature.

An equal split can leave cents undistributed. Brian chose ascending user ID
over selection order so two people entering the same bill get the same result.

Brian chose exact amounts in cents keyed by user ID. Matching keys against
the selection prevents a reordered list from assigning someone else's amount.
A mismatched total is rejected instead of silently changing a share.

Brian chose 10,000 integer basis points for 100%. Independent rounding can
lose cents. Integer division keeps the remainder for each user, so the largest
fractions receive the extra cents and only ties depend on user ID.

Brian chose positive integer weights for shares. Using their sum directly
avoids rounding them to percentages before allocating cents. Exclude a person
by leaving their ID out of the selection.

Brian requested an edit check using the shared dinner. Recalculating from
the current inputs avoids carrying a prior rounding decision into the next
allocation. Tests keep the original request and allocations for comparison.

## December 15, 2026 — Brian's expense input validation

Brian chose to validate the full input separately from rendering a saved
expense. The validator calls the existing calculator so clients cannot
supply allocations or introduce different rounding rules. Check payer IDs
with the same rule as participants. A payer may cover other people without
owing a share. Session validation belongs to Mihir's helper. Confirm Yash's
group fields before implementing membership checks.

Brian requested separate serialization. Return only documented fields
instead of exposing every field in a MongoDB document. Preserve stored
allocations on reads so a future rounding change cannot alter past balances.
Convert audit times to UTC while keeping the expense date unchanged for
monthly reports.

## December 15, 2026 — Brian's expense persistence

Brian chose an integer version starting at one. A version can be compared
exactly without relying on timestamp precision. Store all allocations with
the expense so the amount and shares can change together.

Brian limited the no-retry rule to expense application code. A timeout can
hide a successful write. Require a reload and leave the shared PyMongo
client unchanged so the other features keep their existing behavior.

Read history by group ID. Filtering allocations by current membership would
change past debts when somebody leaves. The read-only history and departure
rules await team agreement.

Brian chose one conditional update. Include creator, group and expected
version in the write filter because another edit can land after the read.
Keep existing allocations for unchanged split inputs, including older ties.

Brian extended the same check to deletion so a stale page cannot erase a
newer edit. Current group access must still be checked before calling the store.

Exercise the real MongoDB filters in the existing isolated Compose check.
A simulated lost response after an actual update covers the case that a
mocked failure before writing cannot demonstrate.

## December 15, 2026 — Brian's provisional access rules

Brian adopted API.md as the working contract while awaiting teammate input.
These are his provisional decisions. Use ObjectIds for the group owner and
members. Require current membership on every expense request and creator
ownership for changes. Keep past bills readable by current members, but
freeze all changes when the saved payer or a participant is no longer a
member. This avoids changing a former member's obligations after departure.

Brian assigned the zero-balance and no-pending-repayment checks to group
departure and removal. This keeps departure policy outside expense math.

The group and expense are separate documents. An edit authorized just
before a removal can land afterward, even changing a departing member's
balance after the zero-balance check. For the classroom MVP, defer strict
coordination while the routes are disabled. Before enabling concurrent
removal with real users, revisit a design where removal and expense writes
both conditionally update the same group record inside transactions. That
would require a transaction-capable deployment and coordination across the
group and expense features. Reading membership twice cannot guarantee it.

PR #7 still checks the session inside the account route. Brian chose to
test the expense blueprint with an injected validator and leave production
registration disabled until Mihir's shared validator is available. This
avoids a second implementation of bearer tokens and session expiry.

Brian authorized independent balance calculations while the shared session
helper is pending. Use each saved allocation and confirmed repayment once,
without rerunning split logic or maintaining stored totals. Group access,
payment confirmation and departure decisions remain separate.

## December 16, 2026 — Brian's split calculator regression review

An independent review exposed two gaps despite full statement coverage.
The invalid-input tests called `validate_expense` directly, so removing
its call from `calculate_split` left all 46 split tests green. Brian
approved testing invalid amounts, invalid IDs and duplicate participants
through the same public calculator that expense requests use.

Python considers 334.0 equal to 334. Comparing totals and allocations by
ID therefore missed float results in ordinary equal and exact splits.
The large-number test caught some precision loss, but could not establish
the result type. The shared allocation check now requires integer cents
for every row, including zero shares, and excludes booleans.

In isolated copies, skipping validation now fails 14 tests. Returning floats
in just one mode fails two tests for equal splits and one each for exact,
percentage and weighted splits. All 46 pass with the unchanged calculator.

## December 16, 2026 — Brian's membership checks on expense reads

Expense history and Insights checked membership before reading bills. A
departure between those queries could expose a later bill. A final membership
check alone misses a person leaving and rejoining during the same request.

Use a read-only MongoDB snapshot session for each request. Check the group
and consume the expense cursor in that session, using the replica set already
required by the ledger. This avoids adding a membership version to every
group operation or rejecting reads whenever an unrelated bill changes.

The original snapshot proposal allowed an authorized request to finish after
removal. To preserve Yash’s revocation check from #28, recheck membership
outside the snapshot after consuming the cursor. This adds one group lookup
to the snapshot approach. Return 403 for a removed reader or 404 for a deleted
group. Current and rejoined members can receive only the original snapshot.
Changes after the final check take effect on the next request. Read failures
return 503 without falling back to unprotected data. Expense writes keep
their existing transaction checks.

## December 16, 2026 — Brian's web release integration

Brian approved preserving the original commits from #2, #4, #5 and #7.
The integrated Flask apps already contain the shared session validator,
the HEAD fix and group navigation. Importing the older app factories and
Dockerfiles could remove those routes and omit nested modules. The local
merges retain the published histories and original evidence while keeping
main's application files. Use Create a merge commit for the integration PR
so the original commit IDs and authors remain reachable.

Mihir's standalone web smoke test could only report unavailable readiness
without the API. Brian chose the actual Compose stack with isolated data,
no host ports and the image's default command. CI checks readiness before,
during and after an API outage. Removing all local Compose images also
removed the release tag in testing, so cleanup removes only project tags.

The web workflow publishes the tested image only on an enabled main push.
Production requires an existing web service and human-managed configuration.
The API workflow is unchanged while the team coordinates delivery. The #5
offline evidence checker remains independent of deployment. Neither target
may use Git's all-zero marker as evidence of a real revision.

## December 16, 2026 — Theo's balance calculations

Theo approved a calculator and tests using saved allocations and confirmed
repayments. Codex found Brian's calculator in PR #10 and extended it on
`codex/theo-balances`. Starting from PR #6 would have duplicated that work.
The branch also uses the updated Git rules, hooks and related tests from
PR #1 at `3543a9d`. The older rules missed some Git option orders.

In the pizza and cab example, counting the same confirmed payment twice
made Brian owe $30 after everyone had settled. Codex used the saved repayment
ID to recognize a repeat across MongoDB and JSON. Matching by amount and
participants would discard legitimate separate payments. Conflicting copies
of one ID raise an error.

The calculator rejects mixed groups and ignores pending payments. The future
confirmation endpoint still needs to enforce recipient authorization and
persist a single confirmation even if a request is retried.

## December 16, 2026 — Theo requires confirmed repayment IDs

Theo chose to reject confirmed repayments without a valid ID to protect
users from incorrect balances. The first version counted each ID-less row
separately for compatibility with mock data. That made a repeated row
indistinguishable from a second real payment. The calculator now requires
a MongoDB ObjectId or its 24-character hexadecimal representation. If a
record contains both `_id` and `id`, they must identify the same payment.
An invalid confirmation stops the calculation instead of returning a
partial balance. Pending payments still have no effect.

## December 16, 2026 — Theo checks individual expenses and Insights

Theo pointed out that a $90 total could hide changes to both expenses.
He asked to call Linh's Insights feature. The balance test now compares
both saved bills and their allocations with a deep copy. A separate test
calls Linh's detailed calculation before payment, while pending, after
confirmation and on a repeat. This checks what the group sees without
duplicating the spending calculation in the test.

The Insights module is still on a separate branch. The integration test
skips when the module is absent. Codex also ran it with Linh's code at
`d76179e` in an isolated copy and checked the API and dashboard with
dummy session and database data. An intentional $70 pizza and $20 cab
swap kept the total at $90 and failed the new comparison.

## December 16, 2026 — Theo integrates the existing account and group flows

Theo requested full local integration without adding new product features.
The integration checkout combines the earlier balances, repayment, frontend
and API CI work with Brian’s expense code at c5769b1, Mihir’s account API at
a801325 and web authentication at 615a300, and Linh’s Insights at 638b5a3.
The application factories now attach the protected routes. A separate status
page preserves the previous connectivity check. Deleted bills can retain a
submission key without an amount. The Insights query now excludes those rows.

No groups branch was published at integration time. Theo approved using
existing registered accounts in a seeded group instead of duplicating group
management. Only the API reads the database. The web host loads the current
group over HTTP and uses the same session checks on the three group pages.

## December 16, 2026 — Theo approves transactional writes in local Compose

Separate standalone writes left a race between expense changes and repayment
reservations. Theo approved a local single-node replica set with a fresh
volume. All financial mutations update a shared group version within their
transaction. This avoids a process-local lock that would miss another worker.
Pending entries reserve both credit and debt. A conflicting expense edit
or deletion rolls back. An unknown commit outcome requires checking history.

A new database exposed a conflict when the first expense index was created
after a transactional group update. The store now prepares the index before
the first transactional command. The race test synchronizes each request
once so a retry does not wait for an already completed participant.

## December 16, 2026 — Theo’s integration preview

Theo requested a local review before committing the integration. No branch
contained all the feature work. Codex compared the published branches in a
separate checkout and prepared a separate patch for the changes needed to
connect them. Applying the whole checkout over the team branch could replace
a teammate’s newer work. Recheck the shared base before applying the patches.

The Undo marker retains the submission key to stop late retries. Checking
only for an explicit false flag would hide older active bills. The local
Insights fix therefore excludes only records marked deleted. Keep it separate
so it can be dropped if Linh supplies the fix. The separate expense and
settlement checks run on disposable data after the Compose recovery check.

## December 16, 2026 — Yash's rules for leaving and deleting groups

Yash decided that members may leave and owners may remove them only at a $0
balance with no pending payments. The owner cannot leave. Removing someone
changes the invite code so they cannot rejoin with the old one. Leaving by
choice keeps the code. One transaction checks the balance and changes the
membership, because a bill saved at the same moment could otherwise leave a
former member owing money.

The agent suggested keeping removal and leaving in one branch because they
share that check, with deletion separate. Yash had proposed splitting rename,
removal, and leaving with deletion, then agreed to the new split. Yash also
suggested ownership transfer and asked how difficult it would be. It is not
built yet.

Deleting a group will be for the owner only and will also require everyone to
be settled, so an owner cannot erase a debt. Yash considered a prompt to
settle up when deletion is refused and deferred it.

## December 16, 2026 — Yash's group deletion

Yash agreed that only the owner may delete a group, and only when everyone is
settled. Bills and payments are deleted with the group in one transaction, so
none are left without a group. Hiding the group and keeping its records was the
alternative, but nobody could open them. Saving a bill updates the group record,
so a bill and a deletion at the same moment cannot both succeed.


### December 16, 2026 — Suspected prompt injection

While preparing my third Insights PR, Codex flagged
instructions-agentic.md as potentially containing
agent-directed instructions. I stopped the session
and preserved the existing work and transcripts.
No security safeguards or hooks were disabled.

## December 16, 2026 — Brian's inline expense entry

Brian approved entering the amount and description directly beside group
history, then submitting with Enter or the button. A separate page and a
confirmation step would slow down the common equal split. The web app
converts decimal text to integer units and shows saved shares. The API
still owns rounding and allocation. Only controlled tests register the
pages until the account and group adapters are available.

Brian requires duplicate protection. Disabling the submit button and
redirecting after success cover repeat clicks and refresh. The web form
also signs a random submission key against the session, group and member
IDs so a changed group requires a fresh form. Validation errors keep the
values and key. An uncertain outcome requires reloading history.

## December 16, 2026 — Brian's duplicate submission protection

Brian approved a submission key scoped to the authenticated creator and
group. A read followed by an insert would allow simultaneous requests to
both succeed. Comparing expenses by amount and description would block
two intentional purchases. A partial unique MongoDB index allows older
unkeyed records and makes one insert win. Every valid reuse returns 409,
including conflicting input. This avoids storing a second copy of the
original request or reporting an edited bill as the original response.

Checking the index before each keyed insert adds one database round trip
but keeps startup independent of MongoDB and avoids a migration step.
At higher traffic, provision the index once before serving keyed writes.

Brian chose version-checked deletion for Undo. A hard delete also removes
the key. A delayed POST could then recreate the expense. Retaining a
minimal record with the key would require changes to every expense reader.
Brian subsequently approved the minimal record after we reproduced the
delayed request in disposable MongoDB.

## December 16, 2026 — Brian's version-checked Undo

Replace a keyed expense atomically while matching its ID, group, creator
and displayed version. MongoDB keeps the ID. Retain only the unique index
fields and the deletion flag. A separate key collection would require
coordinating two documents. Keeping the entire bill would retain financial
details we no longer need. Unkeyed expenses can still be removed outright.

History, balances and insights must exclude deleted records before using
financial fields. A repeated Undo sees a missing expense and never adjusts
balances again. A delayed create still conflicts with the reserved key.
Linh's separate insights PR needs the active filter even for all time.
Keep production routes disabled until shared authentication and the
reader changes are integrated.

## December 16, 2026 — Brian's optional expense details

Brian approved a collapsed section so the usual bill still takes an amount,
description and submit. The browser defaults the date to its local day.
The selected payer can cover other participants without owing a share.
The signed membership snapshot still protects the form, and the API
independently checks membership. Clearing all participants is an error
because silently selecting everyone would charge people the user excluded.

## December 16, 2026 — Brian's custom split inputs

Brian kept equal as the default and requested that switching methods preserve
input. Each method has its own fields keyed by user ID. Hiding the inactive
fields keeps draft values through a switch or validation error. The web app
sends only the selected participants and active method to the API. It converts
dollars to cents and percentages to basis points. Shares use positive whole
numbers. The existing API checks totals and calculates allocations so the
web form cannot introduce a second rounding rule.

## December 16, 2026 — Excluding people after custom entry

Brian asked whether exclusions could change a bill silently. Exact and
percentage splits retain the remaining inputs and require a valid total.
Shares use relative weights, so removing a person changes the denominator.
The form now explains this before submission. Excluded values stay in the
browser for re-selection until submission. The web server independently
filters by participant ID even if a request includes stale fields.

## December 16, 2026 — Brian's expense details

Opening a history row reveals the saved allocations in place. The group
list already includes them, so expanding a row needs no extra request.
Recalculating here could change historical rounding. An excluded payer
still appears in the summary and has no invented allocation.

## December 16, 2026 — Brian's versioned expense edits

Reuse the entry form with the stored split inputs. Bind the expense ID
and version to the signed form. A stale submission keeps the draft visible
but locks saving until reload. Automatically applying it to a newer version
would defeat the API's conflict check. Only a current creator with active
parties sees an edit link. The API independently checks those permissions.

## December 16, 2026 — Brian's Undo interface

Offer Undo once on the history page after a confirmed creation. Bind it
to the group, session, expense ID and creation version. An edit does not
create another Undo action. A stale Undo cannot delete an edited bill.
Send a single DELETE and read history again. No browser balance adjustments
or compensating expenses are needed.

## December 16, 2026 — Brian's expense deletion confirmation

Keep removal inside an eligible history row. Show the description, amount
and date before a separate confirmation so opening the row cannot delete it.
Sign the action, expense ID and displayed version in the same group and
session context as Undo. Both use one DELETE with the original version.
The API checks membership, creator and saved parties again. Retaining the
existing submission key blocks delayed creates without a second balance
adjustment. A stale or uncertain result requires reloading history.

## December 16, 2026 — Theo's isolated repayment checks

Theo approved reserving pending amounts against both parties in the group.
Checking balances and then inserting separately could let two $20 payments
claim the same $30. Codex chose a conditional write against one group
version, with a synchronized test store. Only a known stale version permits
a retry. After an uncertain write, reload history. A proposed UUID per
submission lets users make separate equal payments without counting a retry
twice. Header compatibility and atomic MongoDB writes remain open.

In a cross-check, Codex found that entering a separate $10 receipt could
silently confirm an existing $10 payment. Under Theo’s safety requirements,
Codex chose to return `409 request_conflict` for a matching pending payment.
The recipient must review that payment by ID first. Repeating a saved
request still returns the original record.

Codex also ran 20 races against a temporary MongoDB test adapter. In each
race, only one of two $20 submissions against $30 succeeded. The test used
a conditional update on a single temporary document. The team still needs
to agree on coordinating writes across real expenses and memberships.

A corrupt reservation could inflate the available amount. Codex added
checks to return `503 unavailable` before a write if the saved group data is
invalid. The backend unit tests exercise this with a synchronized test store.

## December 16, 2026 — Theo's protected repayment routes

Theo approved testing a Flask blueprint with injected session, membership
and store checks. This lets the team exercise the full request flow without
copying unfinished account code or enabling production writes before the
owners agree on atomic updates. Balances, repayment limits and departure
checks use the same active bills. Deleted expense markers preserve submission
keys and must never create debt.

## December 16, 2026 — Theo’s balances preview

Theo approved a test-only Flask preview while the repayment API is pending.
Registering the page now with sample data as a fallback could make an outage
look like a real balance. Only tests supply API responses. The page keeps
pending payments out of the official balance but reserves them on both sides
so the form shows how much is still available with each member.
Theo chose a review step over one-click recording so members can check who
paid whom and how much before recording money exchanged outside RunItBack.
The proposed idempotency header still needs Brian’s compatibility review.

Codex found a mismatch during review. A separate $10 receipt could create
a new entry in the preview but confirm an existing pending payment in the
service. Matching amounts alone cannot identify which payment was received.
Codex chose to prompt for review of the pending payment by ID first. A
separate equal receipt can then be recorded. A true retry uses the same key.
The preview and service now return `409 request_conflict` for an ambiguous
receipt without changing balances or history. Senders can still record
equal payments.

## December 16, 2026 — Theo’s protected balances page

Theo approved injecting the host’s login check and group loader while the
team integrates its branches. Importing unfinished modules would block
independent tests. The page checks the group and signed-in identity before
calling the API and leaves session validation and CSRF protection with the
host. Only tests register the blueprint. Keeping the preview separate lets
an API failure surface without showing sample payments.

## December 16, 2026 — Theo's API CI checks

Theo approved a read-only API workflow on pushes and pull requests to main.
Combined coverage could hide gaps in API tests, so only API unit tests count
toward its 80% minimum. A separate run tests both apps and the shared
dinner fixture together. The existing image check starts without MongoDB
and cannot show recovery. A disposable MongoDB on an internal network lets
the same running API lose and regain readiness without using a developer's
database or host ports.
Publishing and deployment are deferred for separate review.

Codex verified readiness over HTTP with a temporary MongoDB 8 instance
and the same local Gunicorn worker before, during and after the outage.
Readiness returned 200, 503 and 200. Health stayed at 200.

Theo asked for a live check before committing. On December 16, Codex
ran the six workflow commands in a temporary Ubuntu 24.04 ARM64 VM
with Python 3.12 and Docker 29.1.3. This kept Docker off the host and
tested the image without publishing. The combined run passed 204 tests.
One Insights test skipped because that module is absent on this branch.

The API container ran without root privileges. Health stayed at 200 and
readiness changed from 200 to 503 and back to 200 across a MongoDB
restart. A deliberately incorrect health response failed the check in a
disposable copy. Both runs cleaned up their resources. A separate test
with a temporary volume preserved a sample record. The workflow itself
uses temporary in-memory storage to test reconnection. The GitHub-hosted
runner, checkout and Python setup actions still need verification.

## December 16, 2026 — Brian's UI integration

Brian chose the finalized desktop and mobile layout for the existing Flask
app. The prototype kept its own groups and balances. The integrated UI uses
the signed-in groups page for the switcher and member dialog, and the
balances page for the expense summary. This adds one read on group pages
and a second on expense history. It keeps permission checks and financial
calculations in their existing services and avoids adding API endpoints.
The forms still submit through the existing routes. The shared calendar
enhances the native date and period fields when dialogs are supported.
