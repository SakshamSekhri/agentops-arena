# Pipelines, verification and deployment

[README](../README.md) · [Architecture](ARCHITECTURE.md) ·
[Live application](https://agentops-arena.vercel.app)

## Current release state

The application is deployed at **https://agentops-arena.vercel.app** on a Vercel
Hobby workspace. Vercel Services builds a Vite frontend and a Python FastAPI
backend in one project. Services is a beta platform feature.

Source is stored in the private
[SakshamSekhri/agentops-arena](https://github.com/SakshamSekhri/agentops-arena)
repository. The current Vercel project is not connected to Git-triggered
deployment. There is no checked-in GitHub Actions workflow. Tests and releases
have been run manually; a source push alone does not update the live app.

The deployed history mode is `temporary_json`. Supabase persistence and
individual user accounts remain unconfigured.

## 1. Development and validation pipeline

```mermaid
flowchart LR
    CHANGE["Inspect and edit source"] --> PY["Python tests with mocked providers"]
    CHANGE --> WEB["npm ci and production build"]
    PY --> UI["Browser integration checks"]
    WEB --> UI
    UI --> SECRETS["Check diff, links and credential exposure"]
    SECRETS --> COMMIT["Commit and push reviewed changes"]
```

From the repository root, install the pinned application requirements and the
optional legacy AI SDK when checking the full original suite:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-llm.txt
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests backend/tests
```

Frontend checks:

```powershell
cd frontend
npm ci
npm run build
npx playwright install chromium
npm run test:e2e
```

Browser checks currently require the local API on port 8000, Vite on port 5173,
a local `.env` access token, and saved measured run fixtures. The suite checks
navigation, actual history rendering, trace/evaluation inspection, exports,
responsive layout and the temporary-response cache. It does not initiate paid
model calls. Live provider runs are a separate, explicit verification step.

Use `git diff --check` and review changed paths before committing. Keep `.env`,
`.env.local`, `.vercel/`, generated histories and dependency directories out of
Git. A successful software test is not evidence that a particular model will
pass every benchmark task.

## 2. Current manual release pipeline

```mermaid
flowchart TB
    SOURCE["Validated source commit"] --> CONTEXT["Verify Vercel account and linked project"]
    CONTEXT --> CONFIG["Confirm environment configuration"]
    CONFIG --> DEPLOY["Deploy from repository root"]
    DEPLOY --> BUILDS["Build web assets and Python function"]
    BUILDS --> READY{"Deployment READY?"}
    READY -->|No| LOGS["Inspect the first failed build or runtime stage"]
    LOGS --> SOURCE
    READY -->|Yes| SMOKE["Public UI, health, API and real benchmark checks"]
    SMOKE --> RELEASE["Share production URL and record evidence"]
```

### Confirm the project

Run commands from the repository root, where the combined `vercel.json` lives.
Check identity and the resolved project before any release:

```powershell
npx vercel whoami --format json
npx vercel project inspect --non-interactive
```

If the directory is not linked, deliberately select the intended project/team
with `vercel link`. Do not let a command choose an unrelated existing project.
Select a plan appropriate to the application and account; the current personal
MVP was deployed on Hobby.

### Configure server variables

For the current app, production needs:

```dotenv
GROQ_API_KEY=YOUR_SERVER_GROQ_KEY
GEMINI_API_KEY=YOUR_SERVER_GEMINI_KEY
ARENA_ACCESS_TOKEN=YOUR_PRIVATE_WORKSPACE_TOKEN
```

These are placeholders. Set real values through the hosting dashboard as
Secrets or pass them privately to the CLI via stdin. Do not put them in command
arguments, screenshots, logs, README examples, or `VITE_*` variables.

For the same-origin deployment, leave `VITE_API_URL` unset. Leave
`ARENA_DATA_DIR` unset to use the runtime's writable temporary directory.
For a separate frontend origin, configure `FRONTEND_URL` to that exact origin.

### Deploy and inspect

```powershell
npx vercel deploy --prod
npx vercel inspect DEPLOYMENT_URL
```

The deployment's initial acceptance message does not establish readiness.
Inspect its actual terminal state and fix failures before declaring success.
For a staged production release, the CLI also supports `--prod --skip-domain`;
verify that deployment before assigning production traffic with `vercel promote`.
If the URL is protected by Vercel Authentication, use the CLI's authenticated
access flow for testing, and review any automation credential it creates.

The source/configuration files that matter are:

| File | Role |
| --- | --- |
| [vercel.json](../vercel.json) | Services, route ordering, explicit homepage, headers and function limits |
| [pyproject.toml](../pyproject.toml) | Python ASGI entrypoint |
| [backend/requirements.txt](../backend/requirements.txt) | Standalone pinned cloud dependencies |
| [.vercelignore](../.vercelignore) | Excludes local secrets, generated files and unrelated artifacts |
| [frontend/package.json](../frontend/package.json) | Reproducible frontend scripts |
| [frontend/package-lock.json](../frontend/package-lock.json) | Exact dependency resolution for `npm ci` |

## 3. Post-deployment verification pipeline

Verify the complete product flow, not only a green build:

1. Open `/` and a deep link such as `/benchmarks`; confirm the React app loads.
2. Request `/health`; confirm `status: ok`, access configuration and active storage mode.
3. Confirm protected API routes reject an anonymous request with 401.
4. Connect through Settings using the owner's arena token.
5. Discover models from the configured provider account.
6. Explicitly run a fictional task through the UI or remote CLI.
7. Inspect its real actions and final-state evaluation, including failed attempts.
8. Compare two selections; verify each run has a distinct ID and independent snapshot.
9. Verify JSON/CSV exports and a mobile viewport.
10. Scan deployed frontend assets for configured credentials without printing their values.

Record the model IDs, task, snapshot version, execution status and score when
reporting live evidence. Individual attempts are not model-wide success-rate
estimates. Provider access and quotas can change; a model can appear in the
catalog and still be unavailable at preflight.

The recorded 10 December 2026 checks are listed in the
[migration report](MIGRATION.md#final-deployed-verification--10-december-2026).

## 4. Durable history setup

SQLite is the simulated environment. It is intentionally separate from the
application history database. To configure Supabase:

1. Create or select the intended Supabase project.
2. Apply [001_arena_history.sql](../migrations/001_arena_history.sql) in its SQL editor.
3. Set either `DATABASE_URL`, or `SUPABASE_URL` with `SUPABASE_SERVICE_ROLE_KEY`,
   as server-side configuration. The direct database URL has precedence.
4. Redeploy so new environment values take effect.
5. Verify `/health` reports `postgresql` or `supabase` instead of `temporary_json`.
6. Save a real run and retrieve it through separate requests after an instance restart.

Direct PostgreSQL connections use Psycopg with prepared statements disabled for
pooler compatibility; configure the required TLS connection settings. The REST
adapter requires HTTPS. The migration enables RLS and denies browser-role
access; trusted backend credentials perform history operations.

This setup does not add individual user ownership or Supabase Auth. Those need
an identity model, authorization checks and corresponding data policies.

## 5. Troubleshooting

| Symptom | Check |
| --- | --- |
| `/health` works but `/` is 404 | Explicit homepage rewrite and the frontend service's built index |
| Assets or deep links are 404 | Service route ordering, output directory and SPA fallback |
| Python requirements parsing fails | Use the standalone backend manifest; avoid the parent include rejected by the observed build |
| SQLite reports a read-only path | Leave `ARENA_DATA_DIR` unset on Vercel or use a writable `/tmp` location |
| API returns 401 | Compare the privately configured server token with the value entered in Settings |
| Provider model discovery fails | Server key, account access, quota and provider availability |
| A listed model fails to run | Preflight error; choose another account-supported tool-calling model |
| A model says done but the task fails | Inspect saved actions and failed goal/guard checks |
| History disappears between requests | Temporary instance storage; configure durable history |
| A run remains `running` | Request/process interruption; current checkpoints do not resume execution |

Review the first failed lifecycle stage before triggering another deployment.
A model failing a benchmark is not automatically a deployment defect.

## 6. Rollback and separate-host option

For a bad application release, inspect previous deployment compatibility and
use the hosting platform's rollback/promotion workflow. Database migrations and
external writes are separate side effects: restoring application code does not
undo them. Confirm the resulting auto-assignment settings after a rollback.

The retained [render.yaml](../render.yaml) can host the Python backend separately:

```text
Build: pip install -r backend/requirements.txt
Start: python -m uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT --workers 1 --no-access-log
Health: /health
```

For that topology, deploy `frontend/` on Vercel with `VITE_API_URL` set to the
backend origin and `FRONTEND_URL` set to the final frontend origin. The current
live application uses the combined Vercel deployment instead. Hosting providers
may impose account verification and resource limitations, even for a selected
free compute plan.

## Proposed CI/CD pipeline — not implemented

The following is a roadmap, not a description of an active workflow:

```mermaid
flowchart LR
    PR["Pull request"] --> CHECKS["Mocked Python tests, frontend build, doc checks"]
    CHECKS --> FIXTURES["Browser tests with deterministic CI fixtures"]
    FIXTURES --> PREVIEW["Protected preview deployment"]
    PREVIEW --> APPROVAL["Review and production approval"]
    APPROVAL --> PROD["Deploy the reviewed production commit"]
    PROD --> VERIFY["Smoke tests and promotion"]
```

Before enabling it: make browser fixtures reproducible without live provider
keys, connect the intended Git repository to Vercel, scope production Secrets
to reviewed jobs, pin CI dependencies/actions, and add explicit release gates.
Do not mark this pipeline as working until its actual runs have been verified.
