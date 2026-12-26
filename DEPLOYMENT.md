# Twiggy Genie on Render

Prepared for review only. No production host or cloud database was provisioned. The web address to submit is the **twiggy-web** HTTPS origin after the acceptance checks below. The API is a separate public service. No personal computer needs to remain running after initialization.

## Estimated monthly cost

On a single-developer Hobby workspace, before tax, exchange fees and usage overages, budget **US$27–27.30/month** at continuous use.

| Resource | Plan | Monthly USD |
|---|---|---:|
| twiggy-api | 0.5c-512mb | 7 |
| twiggy-web | 0.5c-512mb | 7 |
| twiggy-simulator | 0.5c-512mb | 7 |
| twiggy-db | 0.1c-256mb, 1 GB | 6 |
| Storage allowance if billed separately | 1 GB | 0.30 |

Render’s [FastAPI example](https://render.com/articles/fastapi-hosting-cost) includes the first GB. Confirm the [current price](https://render.com/pricing) and the actual Blueprint estimate before provisioning. These are paid resources even when idle.

## 1. Review and provision only after approval

1. Review the Git diff, authorize the deployment files for publication and push the reviewed revision. The pre-deployment commit eb00edf does not include this Blueprint. Never include local data, exports, keys or credentials.
2. In Render connect the GitHub repository, choose New → Blueprint, branch main, path render.yaml. Review resource names, region, costs and billing before accepting. Use a workspace without conflicting resource names. This creates three paid compute services and one persistent paid PostgreSQL 17 database in Singapore. No disk on the app servers is needed. Keep billing and alerting active through January 31, 2027.
3. The Blueprint supplies the variables below. Check the resolved values without sharing the database URL. Standard Render HTTPS subdomains are assumed. If using custom domains, override all related origins together before passkey enrollment. Changing the relying-party hostname can require re-enrollment. Disable automatic Blueprint sync in the dashboard if all infrastructure changes should need manual approval. Service auto-deploys are off.
4. Wait for the API pre-deploy command to succeed. The worker checks the schema before polling. On first provisioning it may start before migrations finish. If necessary restart the worker after the API is healthy. A 200 on /healthz only verifies database connectivity. Do not invite users until the catalogue has been seeded.

## 2. Service configuration

All Python commands use repository root and Python 3.12.16 with uv 0.13.10. Render provides PORT for web services. Keep the frontend root at apps/web. Command lines use Render shell syntax.

| Service | Build | Start |
|---|---|---|
| twiggy-api | `uv sync --locked --no-dev` | `uv run --no-sync uvicorn twiggy.main:create_app --factory --host 0.0.0.0 --port "$PORT"` |
| twiggy-simulator | `uv sync --locked --no-dev` | `uv run --no-sync alembic current --check-heads && uv run --no-sync python -m twiggy.commerce.simulator` |
| twiggy-web | `npm ci --include=dev --no-audit --no-fund && npm run build` | `npm run start -- --hostname 0.0.0.0 --port "$PORT"` |

Only the API runs `uv run --no-sync alembic upgrade head` in pre-deploy. No automatic seed, no migration from the worker or app startup. Before later upgrades verify a recoverable backup and test the migration against a disposable restored copy. Avoid concurrent deployments. Check API first, then worker, then web. If migration fails, stop and investigate. Do not downgrade populated tables automatically.

| Scope | Variables |
|---|---|
| API and worker | DATABASE_URL from twiggy-db internal connectionString, PYTHON_VERSION=3.12.16, UV_VERSION=0.13.10, TWIGGY_ENV=production, TWIGGY_SIM_SPEED=1 |
| API only | TWIGGY_MCP_ORIGIN and TWIGGY_REVIEW_ORIGIN from the API’s RENDER_EXTERNAL_URL |
| Web only | TWIGGY_WEB_ORIGIN from its own RENDER_EXTERNAL_URL, TWIGGY_API and TWIGGY_REVIEW_ORIGIN from the API’s RENDER_EXTERNAL_URL, NODE_VERSION=26.13.0, NODE_ENV=production, NEXT_TELEMETRY_DISABLED=1 |

Origins must be exact HTTPS origins without trailing slash, path or query. Do not set PORT manually or configure test database variables. Keep the database URL out of web settings, client bundles, screenshots and Git. SQLAlchemy selects psycopg for provider PostgreSQL URLs. The API and worker share all persistent state including authorization events and lifecycle deadlines.

## 3. Private one-time seed

Use the authorized original six files under data/raw/twiggy_genie_v1 on your trusted workstation. Ensure permitted private hosting of the catalogue. Do not upload the archive, a dump or the evaluation results. Only the catalogue records and computed city reference points are inserted. The simulator does not need the files. Do not run the evaluator against production.

1. Confirm the target is the new twiggy-db, migrations are current and there is no production traffic. External connections default to denied by this Blueprint. In Render database Networking temporarily allow just your current public IPv4 as a single /32. Never open access to all IPs.
2. Open a private interactive terminal at the repository root with the same reviewed code. Run the commands below. The second command prompts without echo for the **external** database URL from Render. It does not write that URL into a file, command argument or environment variable. Do not run in a recorded session. The command requires verified TLS and refuses connection overrides. If TLS or hostname validation fails, stop. Never disable verification.
3. Remove the /32 allowance immediately even on failure. Verify external access is disabled again and clear the clipboard. The internal connection continues to work.

~~~powershell
uv sync --locked --group dev
uv run --no-sync python -c '
import getpass, sys, certifi, warnings
warnings.simplefilter("error", getpass.GetPassWarning)
from sqlalchemy.engine import make_url
from twiggy.database.session import engine_for
from twiggy.ingestion.seed import seed
if not sys.stdin.isatty():
    raise SystemExit("Use an interactive terminal")
try:
    u = make_url(getpass.getpass("Render external PostgreSQL URL (hidden): "))
except Exception:
    raise SystemExit("Cannot securely read or parse the URL") from None
if u.drivername not in ("postgres", "postgresql", "postgresql+psycopg") or not (u.host or "").endswith(".render.com") or not u.database:
    raise SystemExit("Check the Render external host and database")
if input("Type the destination database name to confirm: ") != u.database:
    raise SystemExit("Cancelled")
db = engine_for(u.set(query={"sslmode":"verify-full","sslrootcert":certifi.where()}))
try:
    print("Inserted catalogue records",seed(db))
except Exception:
    raise SystemExit("Seed failed. Check TLS, access, schema and catalogue integrity privately.") from None
finally:
    db.dispose()
'
~~~

Use PowerShell 7 or Bash. Expected fresh count is 3,120 (120 restaurants and 3,000 dishes). An identical existing seed returns zero. A drift or partial-catalogue error must be investigated without overwriting existing records. The external Render connection and certificate chain must be verified on deployment. The local PostgreSQL rehearsal used the same seed function on a disposable database.

## 4. Acceptance and operation

- Open the API HTTPS /healthz. Expect 200 and a minimal ok response, or 503 on database failure. Confirm /docs, /api/profile and POST /mcp require authentication. Verify the web origin loads and a guest can find R001, add D0001 for ₹343 and preview. This exercises the Next.js /api proxy, not a direct browser cross-origin call. No wildcard CORS is needed.
- Use Inspector with Streamable HTTP at the API origin plus /mcp and a private bearer header. Verify exactly eight tools. Do not paste bearer values into public logs. Reject untrusted origins and foreign orders. Confirm the guest cannot place orders.
- On a synthetic regular account test a real passkey in the separate API /review tab. Verify Secure, HttpOnly and SameSite Strict cookies, separate password login, origin and CSRF checks and the RP ID equal to the API hostname. Test both normal and ₹2,058 approvals. Reject chat-only confirmation, changed carts and replay. Do not use real payments.
- Verify a new order advances through all five states without browser activity. Restart the worker and verify overdue transitions are caught up once. Confirm records survive redeploy. Connection failures trigger pool refresh and capped retries. Check worker logs and actual order progress separately from API health. Alert on repeated failures, exhausted storage, certificate issues and billing interruption.
- Test from a separate network with the workstation offline before submitting the URL. Monitor through the entire availability window. No public URL, production capacity, physical authenticator or uptime guarantee has been verified here.

Provider references — [Blueprint spec](https://render.com/docs/blueprint-spec), [environment](https://render.com/docs/environment-variables), [database access](https://render.com/docs/postgresql-creating-connecting), [health checks](https://render.com/docs/health-checks).
