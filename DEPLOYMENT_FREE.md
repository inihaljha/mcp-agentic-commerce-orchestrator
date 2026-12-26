# Twiggy Genie on Render Free and Neon Free

Use only [render.free.yaml](render.free.yaml). The default render.yaml provisions paid resources. Do not apply it for this deployment. No services are created by reading this file. Wait for approval to publish the reviewed revision and provision resources. Never add billing or approve a paid upgrade.

## Operating envelope

Two Singapore Free web services, one instance each. Next.js serves the UI and its dynamic /api route, keeping the backend bearer credential out of client JavaScript. Static export cannot run this route. FastAPI hosts commerce, independent browser review, Streamable HTTP /mcp and an optional simulator. Neon PostgreSQL holds durable state. Render filesystems are disposable. Use neither SQLite nor a persistent disk here.

- [Render Free](https://render.com/docs/free) shares 750 hours per calendar month across the workspace. Each service sleeps after 15 minutes of inactivity. Four active hours per day each for 31 days consume 248 hours, 12 each consume 744, continuous use consumes 1,488. Count idle tails, other services, build and bandwidth limits. Allow roughly a minute per cold service and retry read requests after startup. Never automate keep-alive traffic.
- [Neon Free](https://neon.com/pricing) lists 100 CU-hours monthly, 1 GB database storage and 5 GB egress per project. At 0.25 CU for four hours daily over 31 days expect 31 CU-hours. Higher autoscaling increases this. Keep five-minute scale-to-zero and use the lowest compute range available. No traffic estimate guarantees a quota.
- Check both usage dashboards before and throughout judging through January 31, 2027. Free capacity, cold starts, resource limits, suspensions and plan changes prevent an uptime guarantee. Stop if a provider requires payment. Do not use a paid workspace.

## 1. Prepare a private database

1. In [Neon Console](https://console.neon.tech), select a Free organization, New Project, PostgreSQL 17 and Singapore if available, otherwise the nearest region. Confirm Free before creation. Use a dedicated empty database and branch. Note their names and the project endpoint.
2. Open Connect, select that branch, database and role, disable connection pooling and select the direct PostgreSQL connection string with TLS and channel binding. Use only the private dashboard and hidden local prompt below. Never put this value in a source file, command line, chat, CI output, screenshot or browser-facing variable.
3. From a trusted local checkout of the exact release with Python 3.12 and uv, confirm authorized access to the six original files under data/raw/twiggy_genie_v1. They must stay ignored. Do not upload them to GitHub or Render. Confirm permission for private hosted catalogue use. For an existing database, take and verify a private backup first and test migrations on a restored copy.

## 2. Migrate once, then seed separately

From the repository root in PowerShell 7 or Bash run `uv sync --locked --group dev`. Then run the following command in an interactive terminal. Check the target against the private dashboard before typing MIGRATE. The secret is scoped to this Python process. The second prompt controls the initial seed. Skip it on subsequent schema releases.

```sh
uv run --no-sync python -c '
import os, warnings, certifi
from getpass import getpass, GetPassWarning
from sqlalchemy import make_url
from alembic.config import Config
from alembic import command
from twiggy.database.session import engine_for
from twiggy.ingestion.seed import seed
warnings.simplefilter("error", GetPassWarning)
try:
    u = make_url(getpass("Direct Neon connection string (hidden): "))
    if (u.drivername not in ("postgres", "postgresql", "postgresql+psycopg")
        or not u.host or not u.host.endswith(".neon.tech")
        or u.host.split(".")[0].endswith("-pooler") or not u.database):
        raise SystemExit("Expected a direct Neon database.")
    print("Confirm endpoint and database privately", u.host, u.database)
    if input("Type MIGRATE to continue: ") != "MIGRATE":
        raise SystemExit("Stopped")
    u = u.set(drivername="postgresql+psycopg", query={
        "sslmode":"verify-full", "sslrootcert":certifi.where(), "channel_binding":"require"})
    os.environ["DATABASE_URL"] = u.render_as_string(hide_password=False)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.current(config, check_heads=True)
    command.check(config)
    if input("Type SEED for initial import or Enter to skip: ") == "SEED":
        engine = engine_for()
        try:
            print("Inserted catalogue records", seed(engine))
        finally:
            engine.dispose()
except Exception:
    raise SystemExit("Stopped. Check private connection, TLS, migration and catalogue state before retrying.") from None
'
```

Expect no new upgrade operations and 3,120 initial records (120 restaurants and 3,000 dishes). An identical repeat inserts zero. Stop on unexpected counts or errors. Never overwrite a partial catalogue. The API startup checks Alembic heads only. It will fail on a missing revision and cannot establish that the seed ran. No build, app or worker migrates or seeds the database.

### Separate runtime access

Keep the migration owner on the trusted workstation only. Leave TWIGGY_REQUIRE_NEON_TLS unset there so the owner command can use its explicit CA bundle. After migrating and seeding, connect interactively as owner using psql with the direct host, database and user, password prompt, verified TLS and required channel binding. Confirm the target with \conninfo. In a dedicated database using schema public, create a restricted SQL login once. Do not grant administrative memberships. Check for inherited PUBLIC grants and restrict schema creation to the owner.

```sql
CREATE ROLE twiggy_runtime LOGIN;
GRANT USAGE ON SCHEMA public TO twiggy_runtime;
GRANT SELECT ON alembic_version, city_references, restaurants, dishes, dish_allergens TO twiggy_runtime;
-- PostgreSQL requires UPDATE on at least one column for SELECT FOR UPDATE.
GRANT UPDATE (id) ON restaurants, dishes TO twiggy_runtime;
GRANT UPDATE (dish_id) ON dish_allergens TO twiggy_runtime;
GRANT SELECT, INSERT, UPDATE ON users, user_profiles, addresses, access_tokens,
  carts, cart_items, budget_proposals, human_sessions, authenticators,
  authorization_challenges, authorization_events, order_confirmations, orders TO twiggy_runtime;
GRANT SELECT, INSERT ON order_items, order_events, profile_allergens TO twiggy_runtime;
GRANT DELETE ON addresses, cart_items, profile_allergens TO twiggy_runtime;
```

In psql use `\password twiggy_runtime` to set a unique strong password through the hidden prompts. Grant CONNECT on the dedicated database if it was revoked from PUBLIC. Keep this role separate from the owner and check its privileges after each migration. The limited catalogue UPDATE grants enable checkout row locks and still allow changes to the named columns. Protect this credential accordingly. Verify the runtime can read alembic_version, cannot create tables in public and can complete the acceptance flow. Stop on permission errors and review individual grants instead of falling back to owner credentials.

## 3. Configure Render

1. After separate publication and deployment approval, sign in to [Render](https://dashboard.render.com/) with a free Hobby workspace. Choose New → Blueprint, connect the reviewed inihaljha/mcp-agentic-commerce-orchestrator repository and select main. Set Blueprint Path to **render.free.yaml** before applying anything. Check the [Blueprint specification](https://render.com/docs/blueprint-spec).
2. Inspect the plan. Expect only twiggy-api and twiggy-web, both Free web services. Abort if any database, disk, worker, paid instance or unexpected item appears. If custom paths are unavailable, use New → Web Service twice with the manual settings below, API first.
3. Enter the direct Neon **twiggy_runtime** connection string only in the API DATABASE_URL secret field. Use the URL-encoded runtime username and password. Replace the whole query with exactly `sslmode=verify-full&sslrootcert=system&channel_binding=require` (no extra options). The free Blueprint rejects other query parameters, pooled hosts and non-Neon endpoints. Use modern libpq on Linux. Verify certificate trust before opening access. Do not disable TLS validation to fix connection failures. Clear the clipboard. Apply only after checking both Free plans.
4. Confirm both deployed public HTTPS origins against the settings below. Use the assigned URLs without trailing slashes or paths. If manual setup requires a URL before assignment, set the exact assigned origin after provisioning and redeploy before testing. Keep auto-deploy off. Deploy API first on subsequent releases, then web.

### Manual fallback and Blueprint settings

**API** Python, repository root, Singapore, Free, health path /livez. Set PYTHON_VERSION=3.12.16, UV_VERSION=0.13.10, TWIGGY_ENV=production, TWIGGY_EMBED_SIMULATOR=1, TWIGGY_RECOVERY_SECONDS=1800, TWIGGY_REQUIRE_NEON_TLS=1, TWIGGY_SIM_SPEED=1, PGCONNECT_TIMEOUT=15 and the protected DATABASE_URL. TWIGGY_MCP_ORIGIN and TWIGGY_REVIEW_ORIGIN both use the API RENDER_EXTERNAL_URL. This host determines the passkey relying party. Keep it stable.

Build
```sh
uv sync --locked --no-dev
```
Start
```sh
uv run --no-sync alembic current --check-heads && uv run --no-sync uvicorn twiggy.main:create_app --factory --host 0.0.0.0 --port "$PORT" --workers 1
```

**Web** Node, root apps/web, Singapore, Free, health path /. Set NODE_VERSION=26.13.0, NODE_ENV=production, NEXT_TELEMETRY_DISABLED=1, TWIGGY_BACKEND_TIMEOUT_MS=90000. TWIGGY_WEB_ORIGIN uses the web RENDER_EXTERNAL_URL. TWIGGY_API and TWIGGY_REVIEW_ORIGIN use the API RENDER_EXTERNAL_URL. Never pass database credentials to this service.

Build
```sh
npm ci --include=dev --no-audit --no-fund && npm run build
```
Start
```sh
npm run start -- --hostname 0.0.0.0 --port "$PORT"
```

## 4. Acceptance and recovery

1. Open the API HTTPS origin with /livez (200 without SQL, 503 for an unexpectedly dead embedded worker), then /healthz (200 with SQL, 503 on database error). Avoid routine external /healthz polling. Check /mcp without a bearer returns 401. With a private test token use Streamable HTTP at the API origin plus /mcp and confirm eight tools.
2. Open the web HTTPS origin. Sign up with synthetic details, set a supported city, address, preferences and budget, search and build a cart. Confirm secure HTTP-only cookies, live cart and tool traces. Open the preview review link as a top-level page on the API origin. Authenticate independently and enroll a passkey. A chat reply cannot approve checkout. Test one approval and a separate second approval above INR 2,000, then verify single-use placement and tracking. Never share review or credential values. Do not loosen CSRF, host, cookie or origin checks.
3. Restart the API with a pending test order. Verify ordered, unique lifecycle events and final delivery. Repeat after natural idle sleep. Verify a cancelled order stays cancelled. Test the actual public link on a separate network before submission. Share only the frontend origin and the protected MCP endpoint as appropriate.
4. One process runs one simulator thread with this configuration. A local committed placement wakes it. It waits until the earlier of the nearest deadline and a fallback scan (900 to 3600 seconds, default 1800). An overlapping instance can miss the local signal. Its scan reconciles committed orders within that interval while running with a healthy database. Allow for additional delay while asleep or disconnected. No external keep-alive is needed. Each idle scan could wake Neon for another five minutes, up to roughly 31 extra CU-hours per 31 days if always awake at 0.25 CU and scanning twice hourly. SQLAlchemy pre-pings reused connections. Operational connection failures in the simulator back off up to 30 seconds. During sleep there is no background execution. Startup, tracking and cancellation reconcile overdue work. Wake signals are process-local. Avoid placements during rolling deploys, check pending orders afterwards and restart if necessary. Liveness checks thread survival only. A hung worker may still appear live. Shutdown waits ten seconds for the worker, logs a timeout and retains the duplicate guard while it is alive. Unexpected failures terminate the worker and cause liveness failure.
5. The UI displays an extended wait message after four seconds. The web proxy allows 90 seconds per backend operation on Free (local default 15 seconds). Only profile, restaurant search and menu requests retry once after a network error or transient gateway status within the same deadline. [Render HTTP limits](https://render.com/articles/why-does-my-render-app-time-out-after-30-seconds) permit this deadline. Client or intermediary limits can differ. Never blindly repeat a timed-out mutation.
6. On failures inspect private logs and usage, check versions, origins, TLS, branch, migrations and catalogue. After a connection error check existing orders before retrying checkout. Roll back only to a schema-compatible release. Never automatically downgrade data. To reverse embedding set TWIGGY_EMBED_SIMULATOR=0 and resume the existing standalone simulator only in an environment where it can run independently (`uv run --no-sync python -m twiggy.commerce.simulator` with the same database and speed). Do not provision a paid worker or leave simulation disabled.
