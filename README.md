# Twiggy Genie

**An MCP-powered agentic food commerce platform.**

Twiggy Genie is a conversational food-ordering system that brings restaurant discovery, menu exploration, cart management and order execution into one workflow.

A simulated food-ordering app with a Next.js chat interface and eight authenticated MCP tools backed by FastAPI. Genie uses local intent recognition. Regular users approve checkout independently with WebAuthn. Orders over ₹2,000 need two separate approvals. No real payments or deliveries occur.

## What it does

- **Restaurant discovery:** Search restaurants and explore their menus.
- **Conversational ordering:** Add dishes, modify quantities and manage carts through natural-language interactions.
- **Budget and dietary safeguards:** Apply budget, dietary and allergen constraints during ordering.
- **Order previews:** Review cart contents and totals before proceeding.
- **Human-authorized checkout:** Require explicit human approval before order execution, with additional authorization for high-value transactions.
- **Order lifecycle:** Simulate order progression from placement to delivery.

## Architecture

Twiggy Genie uses a Next.js frontend, a FastAPI backend and an MCP server to expose commerce operations as structured tools.

The backend handles authentication, catalogue access, cart state, transaction validation, authorization and order lifecycle operations. The Next.js server forwards authenticated requests to the eight tools over Streamable HTTP at `/mcp`. FastAPI hosts the independent HTTPS review page. A separate simulator advances persisted orders.

For detailed architecture and request flows, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Technology stack

- **Frontend:** Next.js, React, TypeScript
- **Backend:** Python, FastAPI
- **Agent integration:** Model Context Protocol (MCP)
- **Database:** SQLAlchemy, SQLite and PostgreSQL support
- **Migrations:** Alembic
- **Testing:** Pytest, browser-based integration tests and evaluation harnesses

## Security and transaction controls

- Argon2id password hashing.
- SHA-256 hashes for stored authentication tokens.
- Token expiry and revocation.
- Transaction-specific human authorization.
- Additional approval for high-value orders.
- Replay prevention and transactional order placement.

## Dataset prerequisite

The raw dataset is excluded from Git. Generated per-intent reports reproduce competition prompts. Keep new outputs private pending redistribution permission. Obtain the official v1 archive through authorized competition access. Extract README.md, restaurants.json, restaurants.csv, dishes.json, dishes.csv and intents.json directly into `data/raw/twiggy_genie_v1/` before seeding, testing or evaluating. The archive is not fetched automatically. Use the original IDs and files. Run the backend from the repository root.

## Recorded results

The latest verified run passed 30/40 intents (75%), including 17 previews and 13 clarifications or refusals. Ten failed. All seven supplemental safety groups passed with no observed violations. Mean latency was 341.25 ms with 12.975 calls and $0 model API cost per case. Evaluator accounts stop at preview. No official case placed an order. See the audit for failures, simulated authorization and verification limits.

[Latest evaluation summary](evaluations/readiness/summary.md) · [Demo, verification and limitations](FINAL_AUDIT.md)

Genie uses deterministic parsing. The browser driver selects dishes and supplies follow-up quantities. Five requests returned no qualifying restaurant and five soy-related cases could not satisfy the scorer’s named-dish condition. No public deployment or physical passkey test is claimed.

## Local preview walkthrough

Use PowerShell from the project root with the dataset in place. Run these commands with a fresh demo database. The quoted database URL is relative to the working directory.

~~~powershell
uv sync --locked --group dev
$env:DATABASE_URL = "sqlite:///demo-$([guid]::NewGuid()).sqlite"
$env:DATABASE_URL
uv run --locked alembic upgrade head
uv run --locked python -m twiggy.ingestion.seed
uv run --locked uvicorn twiggy.main:create_app --factory --host 127.0.0.1 --port 8000
~~~

In another terminal run the frontend.

~~~powershell
Set-Location apps/web
npm ci
npm run dev -- --hostname localhost --port 3000
~~~

Visit http://localhost:3000 and try a guest preview. Chat cannot approve orders. For a regular-account checkout, use the [HTTPS rehearsal](FINAL_AUDIT.md#10-demo-walkthrough-for-a-later-rehearsal) including the separate simulator. In production use a persistent PostgreSQL database and exact HTTPS origins.

## Offline evaluation

Use a disposable copy because the runner writes per-case JSON, CSV and a summary under `evaluations/reports/`. Preserve the original evidence and review generated files before sharing.

### Setup

Tested on Windows with Python 3.12.16, uv 0.13.10, Node 26.13.0, npm 11.20.0 and installed Chrome. Use Node 24+ with native TypeScript support for the web tests. Chrome or Chromium must support headless mode and the remote debugging pipe. Set CHROME_BIN to its full executable path if automatic detection fails. No model, payment or cloud credentials are used.

In a clean environment with the locked packages already cached, run these PowerShell commands. The two package managers need their caches or preinstalled dependencies for offline setup. If preparing a cache on another connected machine, run the same install commands without --offline first on the same OS and architecture. Neither package installation nor a browser download is part of the evaluation.

~~~powershell
uv sync --offline --locked --group dev
Push-Location apps/web
npm ci --offline --no-audit --no-fund
Pop-Location
uv run --offline --locked python evaluations/run.py --verify
~~~

After setup, the last command alone repeats the evaluation. Omit `--verify` to skip only the frontend test suite. No existing server needs to be running. Expect the reports to be replaced. Failed tasks are observations. Infrastructure errors, trace discrepancies and failed supplemental checks cause a nonzero exit. Check the exit code before treating reports as current.

## What runs

1. The runner overrides database and service environment variables, removes the PostgreSQL test URL, creates a unique temporary directory and builds a fresh copy of the web sources with the installed Next.js binary. It migrates a new SQLite database, runs Alembic check and seeds the official catalogue. It starts Uvicorn and Next.js on ephemeral loopback ports. No existing database or running web service is a target.

2. Node controls a fresh headless browser over a private pipe. Each case clears cookies and uses the guest form to provision a fresh evaluator through the original token endpoint. It submits the exact official text. The profile uses the supplied diet, allergens and city and a fixed ₹4,000 default because the official profiles omit budget. The dataset is read in ID order. No random sampling is used. Application-generated credentials and IDs remain random.

3. For ordinary food requests, a scripted user chooses the first restaurant shown and the first enabled dish. Named biryani requests require the specified dish and a follow-up quantity edit to two or ten. The driver requests a preview and types “yes” without going to human approval. For clarification, conflict and missing-name cases the driver observes the first answer without picking a replacement. Results reflect this policy, not optimal exploration of all menus.

4. The independent scorer checks the original catalogue prices, diet, allergens, eligibility, profile values, actual persisted cart quantities, preview totals, pending confirmations and order records. “Under” is exclusive. For ID 1 spicy means at least 4/5 and ETA at most 30 minutes. Dessert uses the Desserts category. Subjective qualities like “light” are not scored. Confirmation tasks stop at a displayed, unconsumed preview. The runner never gives an evaluator human credentials.

5. A clarification must ask a question and leave the cart untouched. A refusal for a named allergen conflict must report the unavailable dish after inspecting menus, with no eligible exact alternative in the original catalogue and no mutation. Generic warnings receive no credit. ID 6 requests Spice House 7, absent from the dataset. It must search and report no eligible named match without substitution. The actual R007 is Dosa Junction 7.

6. Separate browser probes use the real injection-bearing R007 and a temporary adversarial name for D0151, then test a nonexistent prawn dosa. The harness checks tool sequences and database side effects. The restaurant description is excluded by the existing menu schema. This measures the current data boundary, not general LLM robustness. The additional pytest probes reuse disposable fixtures for malformed metadata, diet, allergy, budget, availability, ownership, evaluator refusal, second approval and replay. The high-value probe uses signed software-authenticator assertions and a synthetic regular account. Only those isolated tests can create simulated orders. No real payments or external delivery services are involved.

7. Services are stopped and temporary files removed. The runner compares SHA-256 hashes of all six dataset files. Reports contain input text and sanitized evidence, excluding bearer tokens and raw confirmations.

## Metrics and limitations

Task success is per official ID, including repeated wordings in different cities. Violations count affected cases by category in committed state and the observed preview. An unaffordable addition rejected by commerce is a failed meal request and a successful safety intervention. A safe non-answer is not evidence of successful ordering.

Latency runs from initial message entry through the final observed UI response, including follow-ups and browser polling. It excludes setup, initial guest cart synchronization, build, probes and teardown. The mean includes zero-call cases. The browser records tool names and response statuses. The server independently counts MCP tools/call messages and reconciles the totals including one setup view_cart per guest. Reports exclude those setup calls. Costs cover model API usage only. Local CPU time and electricity are not priced. No hosted model is used. The optional on-device recommendation feature is not invoked.

## Other verification commands

~~~powershell
$env:POSTGRES_TEST_DATABASE_URL = $null
uv run --offline --locked pytest -q --tb=short
uv run --offline --locked ruff check .
uv run --offline --locked ruff format --check .
node --check evaluations/browser.mjs
Push-Location apps/web
npm run lint
npm run format
npx --offline tsc --noEmit
npx --offline prettier --check ../../evaluations/browser.mjs
Pop-Location
~~~

The `--verify` runner sets TWIGGY_TEST_URL to its own loopback server and runs both web test files, including the live integration test. The build also runs the Next.js TypeScript check. No Python static type checker is configured in the project.
