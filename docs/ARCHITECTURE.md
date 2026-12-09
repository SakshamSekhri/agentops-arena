# AgentOps Arena architecture

[README](../README.md) · [Live application](https://agentops-arena.vercel.app) ·
[Pipelines and deployment](PIPELINES.md) · [Migration evidence](MIGRATION.md)

This document describes the implemented MVP. Individual user accounts,
distributed job workers, and durable cloud history are separate extensions.

## Design boundaries

Arena coordinates hosted inference, a controlled support simulation, and an
independent deterministic evaluator. Its two interfaces share execution code:

- **Web:** React calls the authenticated FastAPI endpoints.
- **Remote CLI:** Python calls those same deployed endpoints.
- **Direct CLI:** Python calls the engine and configured history store directly.

The hosted provider proposes tool calls. Trusted application code decides which
operations are available, validates inputs, and performs database writes.
The evaluator runs after execution and its answer configuration is excluded
from model messages. Tool traces record actions and results, not private model
reasoning.

## Component map

| Component | Source | Contract / behavior |
| --- | --- | --- |
| App initialization | [main.py](../backend/app/main.py), [api factory](../workflowbench/api.py) | `create_app(arena=True)` selects cloud routes; the legacy local API remains the default factory mode |
| UI views | [App.jsx](../frontend/src/App.jsx) | Seven views share measured history, task catalog, provider metadata and experiment controls |
| Browser API client | [api.js](../frontend/src/services/api.js) | Adds the workspace bearer token; handles JSON/CSV export and a five-result tab cache |
| Cloud API | [api.py](../backend/app/api.py) | Pydantic request schemas, access gate, CORS, process-local limits, execution/history endpoints |
| Common engine | [agent_engine.py](../backend/app/agents/agent_engine.py) | Fresh environment, preflight, bounded model turns, validated tools, checkpoints, grading and metrics |
| Provider contract | [base.py](../backend/app/providers/base.py) | `models()`, `complete()`, `close()`; normalized `Reply` and `ToolCall` records |
| Groq adapter | [groq_provider.py](../backend/app/providers/groq_provider.py) | Official `AsyncGroq` client and chat/tool-message translation |
| Gemini adapter | [gemini_provider.py](../backend/app/providers/gemini_provider.py) | Official Google Gen AI client, native content/signature preservation, function-response grouping |
| Tool executor | [agent_tools.py](../workflowbench/agent_tools.py) | Allowlisted operations, Pydantic argument validation, step budgets and action records |
| Ticket service | [tickets.py](../workflowbench/tickets.py) | Parameterized SQL and transactional ticket/note operations |
| Seed and tasks | [seed.py](../workflowbench/seed.py), [tasks.py](../workflowbench/tasks.py) | Deterministic fictional data, validated catalog and public task projection |
| Grading | [grading.py](../workflowbench/grading.py) | Consistent final-state read, goal checks, preservation guards and fingerprints |
| Reliability | [scoring.py](../backend/app/scoring.py) | Five operational components, reference budgets, weights and scoring version |
| History | [storage.py](../backend/app/storage.py) | Consistent `save/get/list` interface across PostgreSQL, Supabase REST and atomic JSON files |

## API boundary

The cloud API uses a constant-time comparison against `ARENA_ACCESS_TOKEN`.
Missing server configuration fails closed. Except for health and CORS preflight,
API requests require the token, including the API documentation route.
Public frontend pages are served separately by Vercel's routing/CDN.

This is a **single-owner access gate**. It does not create identities, sessions
for separate users, project memberships, or per-user data policies. Everyone
given the shared token can operate the same workspace.

| Request | Validation and limits |
| --- | --- |
| Single run | Existing task; `groq` or `gemini`; bounded model string; 1–20 tools; timeout 5–120 seconds, default 90 |
| Comparison | Existing task; exactly two distinct provider/model pairs; timeout 5–90 seconds per attempt, default 60 |
| History | `limit` 1–500, default 100 |
| Run lookup | A 32-character hexadecimal identifier |

The API accepts one experiment at a time per process and six experiment starts
per minute per process. One comparison starts two isolated contenders
concurrently with `asyncio.gather`. These controls are not distributed across
Vercel instances. Direct CLI execution does not pass through the API limiter.

HTTP behavior:

- `201`: a run or comparison record was created; task success is in the body.
- `401`: missing or invalid arena token.
- `404`: unknown task or run.
- `422`: invalid request fields, invalid identifiers, or identical contenders.
- `429`: the process is busy or its experiment-start limit was reached.
- `503`: unavailable configuration or storage failure, among other server failures.

A failed model attempt can legitimately return `201` with `success: false`.
Task failure is an experimental result, distinct from an invalid HTTP request.

## Single-run sequence

```mermaid
sequenceDiagram
    actor Client as UI or remote CLI
    participant API as FastAPI
    participant Store as History store
    participant Engine as Common engine
    participant Provider as Hosted provider adapter
    participant Tools as Validated tools
    participant DB as Attempt SQLite
    participant Grader as Deterministic grader

    Client->>API: POST run with bearer token and selection
    API->>API: Validate access, request, task and limits
    API->>Store: Save running record
    API->>Engine: Execute selected task
    Engine->>DB: Create fresh support-v1 dataset
    Engine->>Provider: Discover model and probe function calling
    loop Bounded model turns
        Engine->>Provider: Public instructions, tools and conversation
        Provider-->>Engine: Normalized text and tool calls
        alt Tool calls requested
            Engine->>Tools: Validate allowlisted operation and arguments
            Tools->>DB: Read or update allowed records
            DB-->>Tools: Saved state or query result
            Tools-->>Engine: Result or recoverable error
            Engine->>Engine: Record action and local checkpoint
        else No tool calls
            Engine->>Engine: Finish model loop
        end
    end
    Engine->>Grader: Evaluate final attempt state
    Grader->>DB: Read consistent final snapshot
    Grader-->>Engine: Goal checks and integrity guards
    Engine->>Engine: Calculate operational reliability and usage
    Engine-->>API: Complete execution report
    API->>Store: Save final record
    API-->>Client: HTTP 201 with measured report
```

Direct CLI mode follows the engine portion and saves its final report directly;
it does not create the API's initial `running` record.

### Provider normalization

`Reply` contains final text, normalized calls, input/output token counts,
latency and optional native provider content. Each `ToolCall` has an ID, a name,
and an arguments dictionary.

Groq's adapter converts the common history to chat-completion messages and
returns each response tool call. Invalid JSON arguments become an invalid
argument envelope that the tool validator rejects. The official client has a
30-second request timeout and up to two SDK retries.

Gemini's adapter converts messages to `Content`/`Part` objects and preserves
native model content, including opaque thought signatures, on subsequent turns.
Multiple function results are grouped into the appropriate response content.
Automatic SDK function execution is disabled so the common engine remains in
control. Request timeout is 30 seconds; the configured retry policy has three
attempts. Reported thinking-token usage is included in Gemini output tokens.

Both adapters sanitize known authentication, quota and request failures.
Model discovery is account-specific. A forced harmless function-call preflight
checks actual access and basic tool calling; catalog inclusion is not sufficient.

### Execution and tool boundaries

Each run has a unique directory and SQLite file. The initial data contains
8 customers, 4 employees, 20 tickets, 6 notes, and a `support-v1` version marker.
These are fictional records, separate from application users and history storage.

The model-facing registry exposes eight support operations. `filter_tickets`
dispatches to the shared `search_tickets` implementation, so a trace can show
the normalized operation name. The engine denies unregistered operations,
rejects repeated tool-call IDs, and blocks repeated successful `add_note`
requests with identical argument dictionaries. It does not provide arbitrary
Python, shell, SQL or file execution.

`ToolExecutor` records validated successes and recoverable failures. Actions
contain `step`, `tool`, `arguments`, `timestamp`, `duration_ms`, `success`,
`result`, and `error`. Each completed action is also appended to local
`trace.jsonl`. Checkpoints do not implement job resumption or a durable queue.

This is application-level isolation between trusted tool operations. It is not
an operating-system sandbox for arbitrary generated programs.

## Comparison workflow

```mermaid
flowchart TB
    SELECT["One task and two distinct selections"] --> BASE["Versioned support-v1 fixture"]
    BASE --> A["Attempt A: fresh SQLite"]
    BASE --> B["Attempt B: fresh SQLite"]
    A --> AE["Shared engine + provider A"]
    B --> BE["Shared engine + provider B"]
    AE --> AG["Grade A and save report A"]
    BE --> BG["Grade B and save report B"]
    AG --> VIEW["UI comparison of measured results"]
    BG --> VIEW
```

The two selections may use different providers or different models from one
provider. They share fixture definitions but never share their mutable SQLite
database. Individual reports persist independently; the comparison response
contains both results and a one-trial methodology note. There is no separate
persisted comparison entity in the current schema.

Repeat comparisons before drawing broader conclusions. A single run does not
establish a completion-rate distribution or statistically meaningful ranking.

## Evaluation methodology

The original grader reads a consistent final database snapshot and compares it
with task expectations and the versioned seed. It checks requested field values,
exact note author/text/visibility, unchanged baseline records, unexpected or
duplicate notes, and SQLite/foreign-key integrity.

```text
Goal completion = passed goal checks / total goal checks × 100

Overall success = execution status is completed
                  AND every goal check passes
                  AND every preservation/integrity guard passes
```

Normal timestamp updates on target tickets are allowed. Goal percentage does
not override guards. Reports retain expected/actual values, failure details,
grader/seed versions, and task/state fingerprints. Final-state grading cannot
detect an intermediate edit that was later reverted.

Experimental reliability adds these weights:

| Component | Weight | Operational definition |
| --- | ---: | --- |
| Completion | 0.40 | Original goal percentage |
| Tool accuracy | 0.20 | Successful calls / all executed calls; 0 without calls |
| Data integrity | 0.20 | Passing guards / all guards |
| Efficiency | 0.10 | `min(100, reference_calls / actual_calls × 100)`; 0 without calls |
| Error recovery | 0.10 | Failed calls whose next same-tool invocation succeeds / failed calls; 100 without errors |

Components are normalized to 0–100. The weighted score uses unrounded
components and is rounded for reporting. Weights can be supplied to
`score_execution`; all five must be nonnegative and sum to one.
Reference counts are refund 3, assignment 4, upload 5, billing triage 3, and
duplicate payment 5, with tests against the original demo recipes.

These metrics measure operational properties. A successful tool call may still
target the wrong record. A later successful same-tool call may not repair the
original goal. No-error recovery is flagged `recovery_applicable: false`.
An untouched failed attempt can score 30 from preserved data and no tool errors.
The score never changes deterministic task correctness.

Run duration includes preflight and benchmark execution, with grading outside
the measured engine duration. Token totals and average model-request latency
exclude preflight. Cost stays `null`; no verified price table is configured.

## Data and storage

### Simulated state

The retained SQLite schema contains `metadata`, `customers`, `employees`,
`tickets`, and `notes`, with relationships, constraints and indexes. Every
automatic attempt gets a fresh database. Resetting a legacy manual database is
a separate operation and is not available to the hosted agent.

### Application history

`make_store` selects one backend in this order:

1. `DATABASE_URL` → `PostgresStore` with Psycopg.
2. `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` → `SupabaseStore` through REST.
3. Otherwise → `FileStore` with atomic temporary JSON publication.

The PostgreSQL/Supabase migration defines `public.arena_runs`:

| Field | Meaning |
| --- | --- |
| `id` | Primary key; 32-character hexadecimal run ID |
| `started_at` | Indexed timestamp for recent-history retrieval |
| `payload` | JSONB containing selection, task view, status, actions, evaluation and metrics |

RLS is enabled, browser-role access is revoked, and the trusted backend uses
server credentials. There are no profiles, tenant ownership columns, or per-user
RLS policies in this MVP. Do not describe the schema as multi-user isolation.

Configured storage failures are surfaced rather than silently switching to
temporary history. If a final API history write fails, a local recovery JSON
copy is attempted and the API reports failure to save the result.

### Vercel temporary storage

On Vercel, snapshots and fallback files use `/tmp/agentops-arena` unless a writable
location is explicitly configured. Instances do not share disk or in-memory
rate/concurrency state, and files can disappear on cold starts/restarts.

The browser keeps up to five actual completed responses in the current tab's
session storage so a just-returned result remains inspectable. It merges these
with server history, clears them when the arena token changes, and does not
claim they are cloud persistence. A failed cold-storage lookup may therefore
still have a viewable response in that same tab, but not for another device.

## Failure paths and observability

| Condition | Observable behavior |
| --- | --- |
| Invalid tool arguments / missing record | Failed action is recorded; recoverable result returns to the model |
| Unknown operation | Denied through the allowlist; no arbitrary operation executes |
| Repeated call ID | Engine stops with a sanitized provider error before the repeated action |
| Repeated identical successful note request | Blocked action is recorded; duplicate write is not executed |
| Tool/model-turn budget exhausted | `limit_reached`, with partial state evaluated |
| Engine timeout | `timeout`, with partial completed actions evaluated |
| Handled provider failure | `error`, sanitized message, and evaluation of partial state |
| Model stops before meeting goals | Execution may be `completed`, while `success` is false |
| Process/request interruption | A saved `running` record and local checkpoints may remain; no automatic recovery |

Structured API logs record request method/path, status and duration. Trace
exploration and failed goal/guard details support diagnosis. There is no
separate AI failure-explanation system, global error-monitoring service,
distributed trace collector, or durable worker in this release.

## Deployment topology

The root [vercel.json](../vercel.json) defines `web` (Vite static output) and
`api` (FastAPI) services under one domain. API ingress preserves `/api` paths.
An explicit `/` → frontend `/index.html` rule handles the homepage, with SPA
deep-link routing for other frontend paths.

Python dependencies are pinned in a standalone backend requirements file;
support fixtures are explicitly included in the function bundle. Function
duration is configured to 180 seconds. Local snapshots stay writable in `/tmp`.
Secrets are configured as server environment variables and are not bundled into
the Vite client. No local inference server is used.

See [PIPELINES.md](PIPELINES.md) for the actual manual release workflow and the
CI/CD improvements that remain proposed.
