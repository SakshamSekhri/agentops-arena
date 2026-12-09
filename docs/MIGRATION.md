# WorkflowBench → AgentOps Arena: emergency MVP migration

## Inspected baseline

Baseline: `WorkflowBench`. All 20 Python
source modules, nine test modules, task catalog, schema, requirements, README,
and tracked file inventory were inspected before edits. No original LICENSE
file was present. Attribution is preserved in NOTICE and this README.

Python 3.12.8 baseline with the optional AI SDK installed: **151 passed**.
The reported six CLI formatting failures did not reproduce. An earlier attempt
using the host's global Python failed collection because Typer was absent;
a clean workspace virtual environment resolved that environment problem.

## Existing architecture

The Typer/Rich CLI and optional local FastAPI routes share `TicketService`.
That service performs validated, parameterized SQLite operations. The schema
contains metadata, customers, employees, tickets, and notes with foreign keys,
constraints and indexes. `support-v1` deterministically creates 8 fictional
customers, 4 employees, 20 tickets and 6 notes.

`tasks.py` validates five catalog entries against the seed. `public_task`
excludes internal expected outcomes. `runner.py` creates an independent SQLite
DB per run; the scripted agent or optional Ollama SDK loop calls `ToolExecutor`.
Each action gets validation, a budget check, timing and a trace record.
`grading.py` compares final state against expected changes and baseline
preservation rules. Goal percentage and overall success are separate.
Reports and runs are JSON files published by `storage.py`.

Dependencies flow from CLI/API/runner to tools and services, then ticket input
models and database utilities. Tasks depend on the seed; grading depends on tasks,
seed and state reading. No frontend, authentication, hosted provider, tenant
schema, cloud persistence, comparison API or deployment configuration existed.

## Reuse, modifications and replacements

Reused without rewriting: `agent_tools.py`, `tickets.py`, `models.py`, `seed.py`,
`schema.sql`, `database.py`, `tasks.py`, `task_catalog.json`, `grading.py`,
`demo_agent.py`, `environment.py`, all original tests and CLI behavior.

Modified: `workflowbench/api.py` adds an opt-in Arena factory branch; the local
API remains the default. `requirements.txt` pins the verified baseline runtime.
README now documents both products and preserves the original documentation.
`.gitignore` excludes new generated artifacts and frontend dependencies.

Production replacements are additive: the cloud provider adapters and common
engine replace Ollama in the Arena path, and the history store replaces
file-only persistence when PostgreSQL/Supabase is configured. Original Ollama,
runner and report modules remain available for compatibility. No original
source files were deleted or moved.

## Implemented extension

`backend/app/providers/` contains the common reply contract, official Groq and
Gemini adapters, live discovery, sanitized failures and a capability preflight.
Gemini preserves native content including thought signatures. The single cloud
engine reuses original tools and grading, creates fresh environments, handles
multiple calls, limits time/calls, blocks duplicate note writes and checkpoints
completed actions. Models receive public instructions and fictional tool results,
never evaluator answers, SQL, shell or arbitrary file access.

The API adds single-owner bearer access, exact-origin CORS, bounded synchronous
execution, process-local rate/concurrency limits, traces, evaluation and
comparison. Complete records can persist in PostgreSQL or Supabase; otherwise
the UI and health response disclose temporary JSON fallback. It fails closed
when the access token is missing. This is not multi-user authentication.

React provides Overview, Benchmarks, Model Comparison, Executions, Trace
Explorer, Reports and Settings. Controls fetch actual records, run cloud tasks,
expand traces and export JSON/CSV. CSV cells neutralize formula prefixes.
Empty states appear before measurements. No fabricated benchmark metrics exist.

## Validation evidence

- Original suite: 151 passed before changes.
- First combined engine/API suite: 180 passed.
- Expanded suite including independent SDK wire/translation checks: 185 passed.
- Three browser checks passed: live history/navigation/mobile layout, trace and
  evaluation inspection/JSON export, provider settings and CSV export.
- React production build succeeded.
- Live Groq `openai/gpt-oss-20b`: refund-escalation passed, 100% goal score,
  97.5 experimental reliability, 4 calls, 3.74 s, zero integrity violations.
- Live Gemini `gemini-3.5-flash-lite`: same task passed, 100% goal score,
  97.5 reliability, 4 calls, 22.16 s, zero integrity violations.
- Gemini `gemini-2.5-flash` was listed but rejected as unavailable to new users;
  the failed attempt is retained. The provider-recommended replacement passed.
- The remote-API CLI path was exercised against FastAPI with a real Groq
  duplicate-payment attempt. HTTP execution/history worked; the model changed
  priority but stopped before assignment, status and note completion. The
  original grader correctly returned FAIL with 25% (1/4), and the trace is saved.
- A repeat browser check exposed slow provider discovery delaying the dashboard.
  Loading now updates each data source independently; all three browser checks
  passed again after that fix. The production frontend build passed again.

These are individual measured attempts, not model-wide performance claims.
Final Python result: 185 passed. Final browser result: 3 passed. Source was
pushed to the private `SakshamSekhri/agentops-arena` GitHub repository. Render
workspace access was confirmed, but service creation could not fetch the private
repository; its GitHub integration needs repository authorization. No successful
cloud deployment is claimed. Vercel and Supabase connections are still required.
Cloud database persistence is unverified until Supabase is configured.

The deployment target subsequently changed to Vercel-only because Render
required payment information even for the selected Free service. Vercel's
authenticated workspace was verified as Hobby. The root Services configuration
routes the Vite SPA and FastAPI together, uses writable temporary SQLite
snapshots, and bounds function duration. Supabase remains the durable-history
option; a tab cache retains only actual completed responses during temporary
storage use. Vercel adaptation checks: **187 Python tests passed**, **4 browser
checks passed**, and the production frontend build passed.

## Risks and compatibility

The original evaluator is intentionally coupled to support-v1 and SQLite.
Keeping simulated state in SQLite avoids a risky one-day data-model rewrite.
Final-state evaluation cannot detect reverted intermediate damage. Trace-based
operational reliability is experimental and documented separately from success.
All hosted model availability is account-dependent and checked at runtime.
SDK retries are bounded; quota failures produce saved errors.

Requests are synchronous; process restarts are not resumable. Access and rate
limits are for one owner and one worker, not tenant isolation or a global queue.
Temporary JSON history is ephemeral on Render. PostgreSQL schema setup and
service permissions must be verified in the deployment account. No pricing
claims are made. Missing upstream license terms remain an explicit release issue.

## Final structure and follow-up plan

```text
WorkflowBench/
  workflowbench/       original core, local API and CLI
  backend/app/
    agents/           shared hosted engine
    providers/        common contract, Groq, Gemini
    api.py            cloud API registration
    config.py         server environment settings
    storage.py        PostgreSQL/Supabase/temporary history
    scoring.py        experimental deterministic metrics
    cli.py            cloud CLI sharing the same engine
    main.py           cloud ASGI entrypoint
  backend/tests/      fake-provider engine, SDK and API tests
  frontend/src/       React dashboard and API client
  frontend/tests/     browser integration and layout checks
  migrations/         Supabase history table and RLS migration
  docs/               architecture/migration evidence
  render.yaml         backend deployment settings
  NOTICE              upstream attribution and license finding
```

Milestone 1 analysis is complete: inventory/read source; establish schema and
module dependencies; verify the original suite; map reuse and risks; define the
small additive extension and acceptance checks. The updated prompt authorized
implementation without pausing for the former structural approval.

## Final deployed verification — 10 December 2026

Production URL: https://agentops-arena.vercel.app. The Vercel account was verified
as Hobby. Both the Vite frontend and FastAPI backend are deployed in one project.
An explicit homepage rewrite fixed a public-root 404; the homepage, assets,
deep links, and health endpoint were then verified.

The public browser flow submitted a real Groq refund benchmark, opened its trace
and evaluation, and passed a 390px mobile layout check with zero browser errors.
The task scored 100% completion and 97.5 experimental reliability with four tool
calls. A subsequent live UI comparison passed independently for Groq
`openai/gpt-oss-20b` and Gemini `gemini-3.5-flash-lite`, both at 100% completion
and 97.5 reliability. The remote CLI also successfully discovered models through
the public API, with no local backend needed.

The deployed JavaScript was scanned against the configured secret values; none
were present. Anonymous benchmark-history access returned 401. The automation
bypass created by the verification CLI was revoked, with its count verified as
zero. The existing deployment protection remained enabled.

The root README now describes Arena's implementation and access flow. The
original README is preserved verbatim at `docs/WORKFLOWBENCH_ORIGINAL.md`; NOTICE
and original source attribution remain intact. Documentation contains only an
access-token placeholder, never a working token.

Still incomplete: durable Supabase history and individual user signup/login.
The deployed storage mode is explicitly `temporary_json`, with a tab cache for
recent real responses. All users with the shared token access one workspace.
Projects, custom tasks, extra environments and durable workers remain deferred.
