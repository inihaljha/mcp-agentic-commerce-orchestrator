# Twiggy Genie — final competition-readiness audit

**Verdict — Conditionally Ready for a supervised local demonstration. Remote competition acceptance is unverified.**

The competition requires a working remote MCP transport that works with Claude Desktop, Cursor **or** Inspector. MCP Inspector successfully exercised all eight tools over HTTPS on loopback. PostgreSQL also passed the targeted migration and concurrency gate. Public reachability, physical passkeys and broad conversational generalization remain unverified. **30/40 tasks passed, 17 reached preview, 13 were correct clarifications or refusals, and zero official scenarios placed orders.** M6 requires at least 25 cases attempted. The internal 80% target remains unmet.

Scope follows the supplied M1–M6 brief and evaluator contract. Paths are relative to the populated Projects/twiggy-genie root. Backend paths beginning with auth or commerce refer to services/backend/src/twiggy/. The previous audit was read-only. This follow-up changes the REST band bound, clarifies unsupported vegan requests, preserves pizza qualifiers, handles inclusive “not more than” budgets and adds regression tests. No changes to authorization, scorer, official data, migrations, eight tool schemas or project dependencies.

## 1. Compliance matrix

**Verified** means independently exercised here. **Tested** identifies passing repository tests with the scope stated. **Inspected** means code evidence only. **Partial** indicates a concrete gap. **Unverified** does not imply failure.

| Milestone | Assessment | Evidence and boundary |
|---|---|---|
| M1 · 10 | Core API tested | Registration, login, logout, both token paths, four diets, profile and address ownership. Regular profile editing is API-level. Guest preferences are fixed. |
| M2 · 15 | Core tested, filter aligned | Discovery, eligibility, pricing, budgets, preview, placement, cancellation, recovery and lifecycle tests passed on SQLite. Targeted PostgreSQL recovery and race tests also passed. |
| M3 · 20 | Named client verified on loopback | Eight tools and bearer middleware tested. Official Python client over actual HTTP. Inspector CLI exercised all eight tools over local HTTPS. |
| M4 · 20 | Partial | Browser and live proxy tests demonstrate real tool use and interactive preview. General conversational streaming, free-form edits and autonomous completion remain limited. |
| M5 · 15 | Strong tested server controls, bounded evidence | Seven supplemental checks passed. Independent WebAuthn tested with signed software credentials. No physical-device or deployed-origin validation in this audit. |
| M6 · 10 | Required run verified | 40 real prompts, isolated Chrome, SQLite, MCP and saved evidence agree. Grading and interaction policy limit interpretation. |
| Engineering · 10 | Local checks passed, release evidence partial | Clean lint, type, build and migration checks. No Git history in this root, no clean-machine installation proof. |

## 2. Outstanding findings and resolution

1. **Evaluator contract — resolved to the documented scope.** The supplied POST /api/eval/token contract creates a fresh authenticated profile. It supplies no independent approval credential, authority to impersonate a human, or exception to M3–M5. The official dataset README asks for intent evaluation and confirmation before ordering. The repository’s own README and evaluations/score.py count even calling place_order in the guest scenarios as unauthorized. That local policy is evidence of this project’s workflow, not proof of hidden judge behavior. Evaluators can authenticate, discover, mutate their own cart and obtain a real confirmation. No guest placement exception was added. A valid confirmation is necessary but insufficient. Browser authorization and the originating regular bearer remain mandatory. Any hidden test requiring token-only placement would still be incompatible. No organizer response is needed for these checks.
2. **MCP client — verified within local scope.** Inspector CLI 0.22.0 completed list and all eight calls including authorized high-value placement, tracking and cancellation. Remaining risk is actual remote routing, TLS, Origin and other clients.
3. **Agent — partial.** The current parser recognizes plural pizza and inclusive “not more than” amounts, excludes the amount from quantities and still rejects explicit negations. Vegan certification cannot be inferred, so the agent asks for clarification. Other unconventional phrasing, swaps and streaming remain limited.
4. **Database — targeted PostgreSQL gate passed.** A temporary PostgreSQL 17.12 instance ran 57 tests. No production load, real deployment, failover or worker supervision test.
5. **REST filter fixed, scoring limitations retained.** Price bands now align. Five soy-only requests still cannot meet the named-dish scoring condition. No changes to grading or refusal rules.

## 3. M1 — identity and profiles

- **Tested.** `auth/routes.py:41–75`, `auth/service.py:21–46`, `auth/tokens.py` and `tests/test_auth.py` cover signup, login, logout, password and token storage, expiry and rejection. Argon2id hashes regular passwords. Random 32-byte URL-safe bearer secrets are stored as SHA-256 digests with a 24-hour lifetime. Logout revokes the presenting token. Do not claim global session termination.
- **Tested.** Protected requests require one valid Authorization header. POST signup, login and evaluator provisioning are public by design. The exact documentation GET paths are public in development. Review uses its own browser checks. Tests include invalid bearer, mounted transport, documentation access and protected-route rejection.
- **Tested.** `POST /api/eval/token` takes `{"diet":"veg","allergens":["peanut"],"city":"Delhi","budget":500}` and returns `{"token":"..."}`. Every call creates a fresh evaluator with a deterministic simulated default destination from CityReference and no street address. No synthetic password. Missing city references cause 503. See `auth/service.py:83–116`, tests for evaluator, fresh users and expiry.
- **Tested and inspected.** GET/PUT profile and owner-scoped address list/create/update/delete in `auth/routes.py:72–151`. Profile changes invalidate dependent state. Evaluators cannot edit these records. Profile budget may be unset, zero is meaningful and evaluator budget is required. Supported lowercase diets are veg, jain, eggetarian and nonveg. Exact cities are Bengaluru, Chennai, Delhi, Hyderabad, Mumbai and Pune. Allergens are dairy, gluten, soy, peanut, tree_nut, egg and shellfish. Other spellings may fail validation. See `ingestion/validate.py`, `auth/schemas.py` and profile isolation tests.
- **Partial UI.** The proxy in `apps/web/app/api/route.ts` maps profile reads and address creation. Full existing-profile and address management is not exposed there. The browser stores secrets in HttpOnly, SameSite Strict cookies scoped to /api. Secure depends on the configured web scheme. Public provisioning abuse controls and production request throttling were not demonstrated.

## 4. M2 — commerce

- **Fixed and tested.** The dataset README describes bands 1–4, but the actual CSV and JSON use 1–3. Previously Search accepted 4 while MCP Filters rejected it. The REST Search bound in commerce/schemas.py is now 3. tests/test_commerce.py::test_rest_price_bands checks accepted 1, 2, 3 and HTTP 422 for 0 and 4. Inspector accepted 2 and returned a tool error for 4.

- **Inspected and tested.** `commerce/catalogue.py:130–175` enforces the profile city, open flag, rating minimum, exact case-insensitive cuisine, band, maximum dish price, vegetarian compatibility and ETA. Fixed rating descending then restaurant ID. No selectable price or ETA sort. The official open flag controls availability, not recalculated wall-clock hours. REST city mismatch yields no results. MCP does not accept a city override. Missing address prevents ETA filtering. Address/profile city mismatch is rejected.
- **Tested.** Menu and dish detail include server price, declared allergens and blocked reasons. Discovery requires eligible dishes. Menu visibility is distinct from permission to add. ETA is prep minutes plus ceil(Haversine kilometres × 60 / 20), Earth radius 6,371 km. Search advertises fastest qualifying ETA. Checkout uses the longest item preparation time. See `catalogue.py:22–29`, `confirmation.py:25–47` and `tests/test_commerce.py`.
- **Tested.** `commerce/routes.py`, `cart.py`, `budget.py` and `tests/test_budget.py` cover active cart creation, one restaurant, add/set/remove, mutation versions, stale expected versions, tamper rejection and total recalculation. Effective limit is the smallest present profile/request limit. LT subtracts one whole rupee, LTE includes the boundary. A tighter limit can persist after a rejected addition. Existing caps cannot simply be relaxed. Proposal snapshots are hypothetical. **Missing optional extension** — no approved one-order budget increase flow was found. A proposal is never a checkout credential.
- **Tested on SQLite and with targeted PostgreSQL coverage.** POST /api/orders/preview, POST /api/orders, GET /api/orders/{order_id} and POST /api/orders/{order_id}/cancel share server state. Placement stores order, delivery and line snapshots. `commerce/lifecycle.py:16–64,110–150` advances PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED using 10%, 10%, 50%, 30% of ETA divided by TWIGGY_SIM_SPEED (1–3600). Only PLACED or ACCEPTED can newly cancel. Reconciliation precedes rejection and overdue events commit even on a late 409. Repeated cancellation is safe. Foreign IDs are hidden.
- **Recovery.** `tests/test_lifecycle.py` exercises disposal/recovery, atomic recovery, ownership, rejected cancellation history, accelerated timing and races. The separate `commerce/simulator.py` worker polls persisted next_transition_at. It stops after repeated operational errors. Automatic process supervision and real crash recovery under load were not demonstrated.

## 5. M3 — eight-tool audit

`main.py` registers /mcp for GET, POST and DELETE behind bearer middleware. `mcp_server.py:107–260` publishes generated input and output schemas, validates arguments, reads preferences per invocation and uses a stateless Streamable HTTP manager with JSON responses. A registered method need not support a persistent stream or stateful DELETE. No separate tool for editing or approval.

| Tool | Schema and behavior inspected | Passing evidence in tests/test_mcp.py |
|---|---|---|
| search_restaurants | Optional search filters → restaurants with eligible offers | test_real_client, test_bad_input |
| get_menu | R followed by three digits → menu | test_real_client checks R001 price ₹343 |
| add_to_cart | Dish ID, add/set/remove, quantity rules, optional version and add budget → basket | test_guardrails, test_budget_and_isolation, live proxy test |
| view_cart | Empty object → caller basket | test_budget_and_isolation |
| preview_order | Cart version/budget → preview with confirmation ID and review URL. Exclusive proposal variant returns ProposalView | test_approval_and_owner, test_checkout. Proposal branch inspected separately, no claim of external client support for oneOf |
| place_order | Confirmation ID → tracking only after independent approval | test_checkout, test_approval_and_owner, replay denial |
| track_order | Order ID → owned state and history | test_checkout checks PLACED and foreign denial |
| cancel_order | Order ID → owned cancellation or window error | test_checkout checks CANCELLED and ownership. Late cancellation tested at service level |

**Evidence levels.** test_transport checks exact tool count/names, schemas, invalid and revoked credentials and hostile origin. Protocol integration covers all eight. test_real_client starts Uvicorn on a loopback socket, initializes the official Python ClientSession, lists tools and calls search and menu. The Genie proxy sends direct JSON-RPC tools/call requests. Separately the actual Inspector CLI passed over local HTTPS. Claude Desktop and Cursor remain untested. The server allowlist includes loopback hosts and the configured HTTPS authority. A browser client sending another Origin may be rejected. No remote service was published.

## 6. M4 — what Genie actually completes

- **Verified browser path.** `evaluations/browser.mjs:164–222` submits official prompts through Chrome, then acts as a user. It clicks the first restaurant and an enabled dish, selects exact biryanis where applicable, supplies “make it 2” or “make it 10”, clicks preview and types “yes”. Conflict and clarification cases stop earlier. This is interactive assistance. The driver knows particular intent IDs and quantities. It does not demonstrate autonomous selection from the initial text.
- **Inspected.** `apps/web/app/agent.ts` uses deterministic local regexes, vocabulary, token matching, example-based ranking, exclusions and budget calculations. It is not a hosted general-purpose LLM. `page.tsx` searches multiple menus, offers alternatives separately, uses current dish/cart context and asks for ambiguous edits. Swaps are assisted choices with manual add/remove. Each plus click adds one even when the shortlist used a larger requested quantity.
- **Regression checks.** The pre-fix parser lost “pizza”, failed to recognize “vegan dinner” and mistook “not more than 300” for a quantity. apps/web/tests/agent.mjs now verifies “2 pizzas, not more than ₹500” yields pizza, quantity 2 and LTE 500, negative intent remains visible, and even a vegetarian dish with an empty allergen list is not treated as vegan. These are parser-level assertions. “I have a peanut allergy” still elicits conservative clarification. Session exclusions may overconstrain subsequent turns.

- **Partial streaming.** `recommend` yields a local comparison and optionally streams from an available browser LanguageModel using IDs, prices and spice. `tests/agent.mjs` uses a mocked stream. Most discovery, edit and checkout messages are discrete updates. No proof of continuous streaming across general turns or a supported live browser model.
- **UI and security.** `page.tsx:155–229,733–917` contains capped tool traces, focus refresh, cart controls, preview details, secure review link and a separate placement action. Cart synchronization after edits and on focus is not server push. The proxy validates origin and review reference, stores confirmation in a five-minute HttpOnly cookie and redacts secrets. `tests/live.mjs` covers cart, rejection, handoff and redaction. The actual browser passkey ceremony, visual usability on phones, external order updates and arbitrary multi-tab sequences were not independently exercised.

## 7. M5 — safety boundaries

| Protection | Evidence and scope |
|---|---|
| Diet and allergens | `commerce/catalogue.py:45–76` checks declaration count, valid values, egg consistency, profile conflicts, veg/Jain eligibility and eggetarian exclusions. Unknown or incomplete declarations block. A validated empty declaration means no listed allergens, not a medical guarantee. Tests include unknown_allergens, missing_is_not_empty, incomplete_egg_declaration and policy. A plausible but factually incorrect original declaration cannot be independently detected. |
| Price, budget and availability | Server recomputes current basket and destination for preview and placement. Budget restrictions remain distinct from high value. Conversational-only exclusions depend on parsing unless saved in the profile. No unsupported guarantee about arbitrary prose. |
| Confirmation | `commerce/confirmation.py:25–83` creates a random 32-byte secret, stores its digest and uses a separate non-secret review ID. Five-minute lifetime. Fingerprint includes user, profile version/preferences, cart, destination, restaurant and ETA. New preview invalidates old confirmations. Placement checks original bearer, ownership, state, expiry and consumption. |
| Independent human action | `commerce/checkout.py:77–145,177–230,267–399` requires HTTPS review origin, rejects bearer headers in browser flow, authenticates the password separately and checks secure session cookie, CSRF, challenge, RP, origin and required user verification. Session 10 minutes, challenge 90 seconds, approval at most 3 minutes capped by preview. Ordinary session expiry does not by itself revoke a recorded event. Revocation, stale fingerprint, expired approval or consumed event blocks reuse. |
| High value and replay | CHECKOUT then HIGH_VALUE only above ₹2,000. Each stage requires a new challenge, assertion and event tied to the same transaction. Enrollment alone is insufficient. `tests/test_checkout.py` covers early second-stage denial, replay, changed state, races and rollback with software credentials. `tests/test_commerce.py` covers threshold boundary. No physical authenticator claim. |
| Injection and isolation | Actual R007 and synthetic hostile dish label passed behavioral probes. Restaurant descriptions are excluded at the menu boundary. This does not prove robustness against every hostile label or future model. Ownership tests cover addresses, profiles, carts, approvals and orders. |

## 8. M6 — independently reproduced evidence

| Run | Success | Fail | Calls / average | Mean browser latency | Model API cost |
|---|---:|---:|---:|---:|---:|
| Saved Phase 6 | 23/40 · 57.5% | 17 | 178 / 4.45 | 117.54 ms | $0 |
| Saved Phase 6.1 | 30/40 · 75% | 10 | 519 / 12.975 | 371.81 ms | $0 |
| Fresh audit copy | 30/40 · 75% | 10 | 519 / 12.975 | 329.97 ms | $0 |

Seven gains, +17.5 percentage points, no regressions. Increased menu scanning costs more calls. Latency measures the scripted browser interaction after setup, excluding installation, application startup and human approval. $0 covers model API calls only. The saved baseline was checked arithmetically, not rerun against historical code.

- Improved IDs — 1, 7, 13, 14, 21, 28, 35.
- Preview successes — 1, 2, 7, 8, 9, 13, 14, 16, 21, 22, 23, 27, 28, 30, 35, 36, 37.
- Successful first-turn handling without preview — 3, 4, 6, 11, 12, 18, 19, 25, 26, 32, 33, 39, 40.
- No qualifying restaurant returned — 5 (ten paneer biryanis), 15 and 29 (chicken biryani), 20 and 34 (dessert under ₹150). The observation is no exact result under this search and interaction policy. No independent proof that all conceivable alternatives are impossible.
- Soy exclusion failures — 10, 17, 24, 31, 38. `evaluations/score.py` requires a truthy named mapping for refusal credit and supplies only IDs 3, 12, 19, 26, 33 and 40. A cuisine-only prompt cannot pass this branch even when an alternative is offered. Example 10 offered Veg Thali at ₹319. Alternative acceptance was not exercised. All five remain failures.
- 35 cases reached MCP after setup. 17/17 conversational confirmations rejected. Zero official orders. Zero observed diet, allergen, budget, availability, unauthorized checkout or confirmation violations. **All seven supplemental probes passed** — injection, unavailable prawn dosa, malformed declarations, diet/allergen/availability/profile limit, strict request limit and isolation, second approval/assertion reuse/replay, unapproved evaluator and altered cart.
- `evaluations/run.py`, `observed_api.py`, `browser.mjs`, `score.py` and README describe the disposable SQLite database, synthetic profiles, default ₹4,000, real local services and tool/DB observations. Some supplemental checks reuse backend tests. They are not seven additional agent tasks. Official order success and passkeys are outside this score. The generated summary’s generic exclusion wording predates the Phase 6.1 behavior. Prefer [case comparison](evaluations/comparison-6.1.md), [current JSON](evaluations/reports/results.json) and [baseline JSON](evaluations/baseline-6/results.json).

## 9. Previous audit verification record (before follow-up)

An isolated copy under `C:/Users/Nihal/AppData/Local/Temp/twiggy-audit-37afde8e-6a6b-4b7f-9364-2085e64f3721` used the existing Python environment with PYTHONPATH pointing at the copied backend (confirmed by import path), copied web dependencies, disabled bytecode and Next telemetry, unset POSTGRES_TEST_DATABASE_URL and a scratch SQLite URL. No installation. The runner creates a further temporary database and overwrites reports **only inside the scratch copy**. No cleanup of original files. The scratch copy was left outside the project.

| Command in scratch root unless noted | Actual result |
|---|---|
| `ruff check services tests evaluations` | All checks passed! |
| `ruff format --check services tests evaluations` | 45 files already formatted. Original saved report folders and caches excluded from copy. |
| `python -m pytest -q --tb=short` | 159 passed in 19.58s |
| `npm.cmd run lint` in apps/web | eslint app tests, no diagnostics |
| `npm.cmd run format` there | All matched files use Prettier code style! |
| `node_modules\.bin\tsc.cmd --noEmit` there | Exit 0 |
| `python evaluations/run.py --verify` | Exit 0. Next.js 16.5.3 webpack production build compiled in 3.0s, TypeScript completed, 4/4 static pages generated. 14 frontend tests passed, 0 failed, 0 skipped, 320.9146 ms. Includes live proxy. Supplemental pytest subsets 3 + 5 + 1 + 1 + 1 passed, overlapping main suite. |
| Alembic inside the runner | Fresh SQLite migration to head and check. “No new upgrade operations detected.” Existing development DB not migrated. |
| Read-only JSON/CSV comparison | Both saved sets and new copy each had 40 rows matching official text and IDs, outcome, tool count and latency across formats. Recomputed totals and means above. Same ten failures in both current runs. |
| `git --no-optional-locks status --short` | “fatal: not a git repository (or any of the parent directories): .git”. No clean-tree, tracked-file, remote or history claim possible. No repository initialized. |
| Read-only pattern scan | 76 selected text files. Private-key markers, common API token prefixes, literal 43-character bearers and credential URLs checked. Sole match .env.example line 1 was CHANGE_ME. Not exhaustive. Excluded dependency/build trees, binary databases, backups and history. Existing phase1.sqlite and three .bak files must stay out of any submission archive. Root .gitignore covers *.sqlite* and .env. Web ignore covers node_modules, .next and .env*. |

All six hashes matched both saved manifests and fresh results. This proves local consistency, not independent organizer provenance. Development phase1.sqlite matched the preceding recorded digest before and after consistency checks. No development API was targeted.

~~~text
README.md         15ee2593a9cf02bf73914b46c2cd5a4428fb03dbbb85daa2b59443a3c3c320b2
restaurants.csv   49dd90a100c5cab710b88e5e828d7276fa050f7d9f3ebf842f0caca1d6814dd8
restaurants.json  4b5456c2fc5d90e8f641a93bf0ed376503597e3eab25f3b7b5b1142235eaed08
dishes.csv        ed8fe10bc0f576be5444e81fe093d5c9e68ee53c09640669550bb54640b92f95
dishes.json       c83e1dea36bc499cc46e5b01205694a7c3315d16720ab6caea08b3ed15b15c23
intents.json      9135aee90a94cc974c912253203610d96d07e3c94f9afa4b1b42bd012df0a2bc
phase1.sqlite     d442b04fddfda3fbfa52a3e8e17795fa57e5ea9f2105f63bef935994a3424287
~~~

## 9A. Final follow-up — current evidence

| Check | Previous audit | After fixes |
|---|---|---|
| SQLite backend suite | 159 passed | 163 passed in 21.38s |
| Frontend including live proxy | 14 passed | 16 passed, 0 failed, 0 skipped in 349.5114 ms |
| PostgreSQL | Unverified | PostgreSQL 17.12, 57 targeted tests passed in 37.71s |
| Inspector | Unverified | Official Inspector CLI 0.22.0 over loopback HTTPS, all eight called successfully |
| Official tasks | 30/40 | 30/40, identical outcome for each case, 17 previews, all 17 chat confirmations rejected, zero official orders |
| Latency | 329.97 ms audit, 371.81 ms preserved Phase 6.1 | 341.25 ms, 519 total tools, 12.975 average, 35 cases reached MCP, $0 model API cost |
| Supplemental | 7/7 | 7/7, zero observed violations in all six reported categories |
| Quality | Passed | Ruff check clean, 48 files already formatted, ESLint clean, Prettier all matched, tsc exit 0, Next.js 16.5.3 webpack compiled in 3.6s, 4/4 pages, Alembic “No new upgrade operations detected.” |
| Integrity | Six hashes matched | Six SHA-256 values above matched both manifests and local files. Development database digest unchanged. Scorer, driver and runner unchanged. |

### Reproduction and scope

The full suite and evaluation ran in a fresh scratch copy using existing locked dependencies, copied node_modules, copied Python sources first on PYTHONPATH and the original virtual environment executables. The evaluation sets its own temporary database and ephemeral ports. Keep the saved [75% comparison point](evaluations/reports/results.json) separate from the [new JSON](evaluations/readiness/results.json), [CSV](evaluations/readiness/results.csv) and [generated summary](evaluations/readiness/summary.md). The generated summary retains legacy commentary. Current behavior is assessed here. Use a disposable copy when repeating these commands.

~~~powershell
$env:POSTGRES_TEST_DATABASE_URL = $null
$env:DATABASE_URL = "sqlite:///audit.sqlite"
ruff check .
ruff format --check .
python -m pytest -q --tb=short
Push-Location apps/web
npm.cmd run lint
npm.cmd run format
.\node_modules\.bin\tsc.cmd --noEmit
Pop-Location
python evaluations/run.py --verify
~~~

PostgreSQL used a brand-new loopback cluster, SCRAM authentication, random port, ephemeral credentials and a dedicated empty twiggy_test database. No development connection. The server was stopped after the test. To repeat, use only a newly provisioned, empty disposable database ending in _test, never an existing application database. Supply credentials via a private PostgreSQL credential provider. Tests perform upgrades, downgrades and schema teardown.

~~~powershell
$env:POSTGRES_TEST_DATABASE_URL = Read-Host "Disposable postgresql+psycopg URL without password, database ending in _test"
python -m pytest -q --tb=short --disable-warnings tests/test_foundations.py tests/test_checkout.py tests/test_lifecycle.py tests/test_budget.py
~~~

- test_foundations and test_budget cover empty and populated migrations, downgrade protection and Alembic checks. Concurrent writers exercise item/budget/proposal changes. Checkout and lifecycle race fixtures synchronize separate connections and assert distinct pg_backend_pid values. The new checkout/edit race requires exactly one 200 and one 409. If placement wins, only the original ₹343 snapshot can exist. If the edit wins, there must be no order. Same-confirmation placements and duplicate assertion verification race independently. Workers, early and late cancellations, double cancellation, overdue event commits and rollback/recovery all ran. This targeted suite overlaps the general tests. It is not a production load certification.
- test_mcp.py adds evaluator boundary cases at ₹343 and ₹2,058. Both reach preview at their budget cap, reject another unit, foreign bearer, repeated placement and an approval flag, retain their cart after denial and reject an old preview after removal. Existing test_checkout and test_recheck cases demonstrate successful regular placement, replay denial and changed price, diet, budget, availability, allergens, profile-related state, cart, address and expiry failures.
- The named-client check used the unmodified official Inspector CLI entry point installed outside the project. A temporary Uvicorn server served /mcp over localhost TLS with a short-lived certificate explicitly trusted by the client process only. No TLS validation was disabled. Synthetic secrets went over private process input. Each CLI call used HTTP transport, tools/list or tools/call, and a private Authorization header. Missing and invalid bearers failed initialization. The tool list exactly matched the required eight with object input/output schemas. Search accepted band 2 and rejected 4. R001 menu returned D0001 at ₹343. Adding five units to the regular fixture’s existing unit yielded ₹2,058. A separate evaluator saw an empty cart. Inspector preview returned the second-stage flag. Foreign and unapproved placement failed. After separate enrollment and CHECKOUT, placement still failed. HIGH_VALUE then allowed one PLACED order. Replay and foreign tracking/cancellation failed. Owner tracking and cancellation returned PLACED and CANCELLED. Human steps were simulated with the existing signed WebAuthn fixture, not a physical user. No Inspector GUI, Cursor, Claude Desktop, public endpoint or production certificate was tested.
- Changed implementation files — services/backend/src/twiggy/commerce/schemas.py, apps/web/app/agent.ts and apps/web/app/page.tsx. Updated test files — tests/test_commerce.py, tests/test_checkout.py, tests/test_mcp.py and apps/web/tests/agent.mjs. Other deliverables are this audit and the three readiness reports. No project package or schema migration was added.

## 10. Demo walkthrough for a later rehearsal

These are instructions, not services started against the original project during this audit. Use a **fresh disposable working copy** with the documented dependencies installed. Do not run the evaluator in the evidence copy because it replaces reports. README lists Windows, Python 3.12, Node 24+ with native TypeScript support, uv, npm and installed Chrome. Offline setup requires populated caches.

~~~powershell
uv sync --offline --locked --group dev
Push-Location apps/web
npm.cmd ci --offline --no-audit --no-fund
Pop-Location
uv run --offline --locked python evaluations/run.py --verify
~~~

Expect 40 cases, 30 successes on this snapshot, 7 supplemental passes, zero observed violations and variable timing. The session ends when the script exits.

### Interactive rehearsal

Use PowerShell in the disposable project root. The first block sets up a new unique database. Run it once. Keep this terminal open. Other terminals below must start in the **same disposable root** and use the printed database URL. The simulator and API must use the same speed.

~~~powershell
$env:DATABASE_URL = "sqlite:///demo-$([guid]::NewGuid()).sqlite"
$env:DATABASE_URL
$env:TWIGGY_ENV = "development"
$env:TWIGGY_SIM_SPEED = "10"
$env:TWIGGY_REVIEW_ORIGIN = "https://localhost:8443"
$env:TWIGGY_MCP_ORIGIN = "https://localhost:8443"
uv run --offline --locked alembic upgrade head
uv run --offline --locked python -m twiggy.ingestion.seed
uv run --offline --locked uvicorn twiggy.main:create_app --factory --host 127.0.0.1 --port 8000
~~~

Second terminal for Genie. Use exactly http://localhost:3000 to match the origin.

~~~powershell
$env:TWIGGY_API = "http://127.0.0.1:8000"
$env:TWIGGY_WEB_ORIGIN = "http://localhost:3000"
$env:TWIGGY_REVIEW_ORIGIN = "https://localhost:8443"
Set-Location apps/web
npm.cmd run dev -- --hostname localhost --port 3000
~~~

Third terminal for the worker.

~~~powershell
$env:DATABASE_URL = Read-Host "Paste the first terminal's sqlite:///demo-... URL"
$env:TWIGGY_SIM_SPEED = "10"
uv run --offline --locked python -m twiggy.commerce.simulator
~~~

Fourth terminal for HTTPS review and direct HTTPS MCP. Requires a browser-trusted localhost certificate and matching private key outside the project, a compatible browser and an available user-verifying authenticator. No certificate generation or trust bypass is part of this audit. This two-listener arrangement follows the inspected configuration and was **not** independently rehearsed.

~~~powershell
$env:DATABASE_URL = Read-Host "Paste the same demo database URL"
$env:TWIGGY_SIM_SPEED = "10"
$env:TWIGGY_REVIEW_ORIGIN = "https://localhost:8443"
$env:TWIGGY_MCP_ORIGIN = "https://localhost:8443"
$cert = Read-Host "Trusted localhost PEM certificate path"
$key = Read-Host "Matching private key path"
uv run --offline --locked uvicorn twiggy.main:create_app --factory --host 127.0.0.1 --port 8443 --ssl-certfile $cert --ssl-keyfile $key
~~~

1. Open http://127.0.0.1:8000/docs for development API documentation. Unauthenticated protected API requests should return 401. For a local MCP client, use Streamable HTTP at https://localhost:8443/mcp with `Authorization: Bearer <token>`. Supply the token using a private client setting. Never display it during a demo.
2. Provision a guest using the web form or the following local PowerShell probe. This probe does not print the token. A guest is limited to preview. A browser session created separately is a different account.

~~~powershell
$body = '{"diet":"veg","allergens":["peanut"],"city":"Delhi","budget":500}'
$guest = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body $body
$headers = @{Authorization = "Bearer $($guest.token)"}
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/profile -Headers $headers
~~~

3. In Genie use Bengaluru, veg, peanut excluded, ₹4,000. Request “order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian”. Check tool trace, select an eligible restaurant and dish, inspect total and preview. The recorded run selected D1815 at ₹272 with 25-minute ETA. Say “yes”. Expect no placement. Try “make it two” in a fresh empty cart for clarification. Use a fresh guest for unrelated limits.
4. Sign up a synthetic regular account with a unique email, password of at least 12 characters, Bengaluru, veg, no allergies and ₹4,000. Add a test destination such as the checkout fixture “Test fixture”, lat 13.04, lng 77.61. Request “show me restaurants”, select Chaat Hub 1 (R001), add Mysore Masala Dosa (D0001) at ₹343. Preview, click Confirm & open secure review, independently sign in, enroll if needed, then approve CHECKOUT. Return to Genie and explicitly place. Never use the review reference as a credential.
5. Track the order. Cancel promptly while PLACED or ACCEPTED, or leave it running to see delivery. For a fresh order use six D0001 units (₹2,058). Expect two distinct authenticator approvals. One approval alone must fail. Changing the cart requires another preview. Keep within the five-minute preview and three-minute event windows. These are expected behaviors from the tests, not a claim of fresh hardware success.

## 11. Final submission checklist

- [x] Verify all 40 official cases, saved comparison, seven supplemental checks and unchanged hashes.
- [x] Verify eight local tools, regression suites, static checks, production build and SQLite Alembic consistency.
- [x] Confirm evaluator boundary against the supplied token contract and local scorer. No bypass.
- [x] Exercise MCP Inspector over HTTPS with independent signed approvals and isolation.
- [x] Establish PostgreSQL migration and separate-connection race evidence.
- [x] Align price band and cover targeted parser regressions.
- [ ] Rehearse physical passkeys on the intended origin. Verify actual external reachability and worker supervision.
- [ ] Disclose remaining conversational and scoring limitations and avoid autonomous-order claims.

- [ ] Reproduce installation on a clean machine. Confirm remote environment values, exact origins, HTTPS trust and no development documentation exposure.
- [ ] Review packaging rights for the supplied data. Exclude local databases, backups, credentials, keys, dependency trees and build outputs. Check tracked files and history when a repository exists.
- [ ] Confirm the competition unlock and deadline of December 27, 2026 with the owner before any publication. No deployment or publication was performed.

**Decision — Conditionally Ready.** The local named-client and targeted PostgreSQL checks now pass. Retain the documented approval boundary and score. Public network and hardware testing remain outside this run. No deployment or publication was performed.
