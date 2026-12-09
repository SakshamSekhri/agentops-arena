<p align="center">
  <a href="https://agentops-arena.vercel.app">
    <img src="docs/images/hero-banner.svg" alt="AgentOps Arena — Agent Reliability, Measured" width="100%" />
  </a>
</p>

<p align="center">
  <a href="https://agentops-arena.vercel.app"><img src="https://img.shields.io/badge/Live_Demo-agentops--arena.vercel.app-bce98b?style=for-the-badge&logo=vercel&logoColor=172114&labelColor=12151c" alt="Live Demo" /></a>
  <img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=for-the-badge&logo=python&logoColor=white&labelColor=12151c" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white&labelColor=12151c" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React_19-Vite_8-61DAFB?style=for-the-badge&logo=react&logoColor=black&labelColor=12151c" alt="React 19" />
  <img src="https://img.shields.io/badge/Tests-190_Passed-bce98b?style=for-the-badge&labelColor=12151c" alt="190 Tests Passed" />
</p>

<p align="center">
  <a href="#-live-ui-showcase">UI Showcase</a> ·
  <a href="#-end-to-end-execution-pipeline">Pipeline</a> ·
  <a href="#-system-architecture">Architecture</a> ·
  <a href="#-custom-json--csv-datasets">Custom JSON / CSV</a> ·
  <a href="#-quick-start">Quick Start</a> ·
  <a href="#-full-project-structure">Project Structure</a> ·
  <a href="#-roadmap--everything-that-can-be-added">Roadmap</a>
</p>

---

> **Why AgentOps Arena?**
> An AI model can write *"Done! I updated the ticket"* while leaving the database unchanged—or breaking unrelated records. **AgentOps Arena** puts hosted models inside an isolated SQLite support workspace, lets them act only through 8 validated tools, and grades the **saved database state** deterministically.

---

## ⚡ At a Glance

| Feature | Implementation |
| --- | --- |
| **Live Deployment** | **[https://agentops-arena.vercel.app](https://agentops-arena.vercel.app)** (Vercel Services: React + FastAPI) |
| **Interfaces** | Interactive **React Dashboard** + **Python CLI** (Direct & Remote API modes) |
| **Cloud Inference** | **Groq** & **Google Gemini** via official Python SDKs (filtered to reliable tool-capable models) |
| **Built-in Benchmark** | 5 deterministic customer-support workflows on `support-v1` (`8` customers, `4` employees, `20` tickets, `6` notes) |
| **Custom Data Upload** | Upload or paste **JSON** or **CSV** datasets & define custom grading rules (`custom-v1`) |
| **Grading & Scoring** | Exact final-state checks + 6 integrity/preservation guards + `arena-1.0` reliability score (`0–100`) |
| **Persistence** | PostgreSQL (`DATABASE_URL`) → Supabase REST (`arena_runs`) → Temporary JSON + Browser Tab Cache |
| **Access Control** | Owner-managed `ARENA_ACCESS_TOKEN` Bearer gate (API keys remain server-side only) |

---

## 📸 Live UI Showcase

<table>
  <tr>
    <td colspan="2">
      <strong>Head-to-Head Model Comparison</strong> — Run Groq and Google Gemini side by side on identical isolated snapshots.<br/><br/>
      <img src="docs/images/model-comparison.png" alt="Model comparison in AgentOps Arena" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>Execution Trace Explorer</strong> — Inspect every tool call, arguments, returned result, error, and latency.<br/><br/>
      <img src="docs/images/execution-trace.png" alt="Execution trace explorer" width="100%" />
    </td>
    <td width="50%">
      <strong>Deterministic Evaluation &amp; Reliability</strong> — Inspect goal checks, preservation guards, and the 5-component score.<br/><br/>
      <img src="docs/images/evaluation.png" alt="Evaluation and reliability breakdown" width="100%" />
    </td>
  </tr>
</table>

---

## 🔄 End-to-End Execution Pipeline

<p align="center">
  <img src="docs/images/pipeline-diagram.svg" alt="End-to-End Benchmark Execution and Grading Pipeline" width="100%" />
</p>

### How an experiment runs step by step

1. **Choose or Upload Scenario:** Pick one of the 5 built-in `support-v1` tasks or upload a **JSON / CSV** dataset and custom task (`custom-v1`) via `POST /api/datasets/parse`.
2. **Create an Isolated Snapshot:** Every run seeds a brand-new per-attempt SQLite database (`environment.db`), so parallel comparisons never interfere with each other.
3. **Preflight Capability Probe:** `verify_model()` runs a harmless `arena_capability_probe` call before spending task turns—and falls back once from forced `tool_choice` to `AUTO` mode if a model rejects forced calling.
4. **Bounded Agent Loop:** The model receives only public task instructions and 8 allowlisted tool schemas (never the grading rules). Each call passes Pydantic validation, executes through `TicketService`, and logs to `trace.jsonl` (max `20` calls, `90s` timeout, duplicate successful notes blocked).
5. **Deterministic Final-State Grading:** `evaluate_task()` checks every requested ticket update, required internal note, unrelated-row preservation, and SQLite foreign-key integrity.
6. **Reliability Scoring & History:** `score_execution()` computes the `arena-1.0` score, saves the run to the configured history store, and displays it in the UI / CLI.

```mermaid
flowchart LR
    A["Task + Data (support-v1 or custom JSON/CSV)"] --> B["Seed Isolated SQLite DB"]
    B --> C["verify_model Preflight Probe"]
    C -- "Rejected" --> X["Sanitized Error (400/404/429/503/504)"]
    C -- "Passed" --> D["Bounded LLM Tool Loop (max 20 calls)"]
    D --> E["8 Validated Ticket Tools"]
    E --> B
    E --> F["trace.jsonl Checkpoints"]
    X --> G["Deterministic Grader (evaluate_task)"]
    D --> G
    G --> H["arena-1.0 Reliability Score"]
    H --> I["History Store & UI Report"]
```

---

## 🏗 System Architecture

<p align="center">
  <img src="docs/images/architecture-diagram.svg" alt="AgentOps Arena System Architecture" width="100%" />
</p>

```mermaid
flowchart LR
    UI["React 19 SPA"] --> API["FastAPI + Bearer Access Gate"]
    CLI_R["CLI (--api-url remote)"] --> API
    CLI_L["CLI (direct mode)"] --> ENG["Shared Agent Engine"]
    API --> ENG
    ENG <--> PROV["Groq & Gemini Adapters"]
    PROV <--> CLOUD["Hosted LLM APIs"]
    ENG --> TOOLS["ToolExecutor + TicketService"]
    TOOLS <--> DB[("Isolated SQLite DB")]
    DB --> EVAL["Final-State Evaluator"]
    EVAL --> SCORE["Reliability Scorer"]
    SCORE --> STORE[("Postgres / Supabase / Temp JSON")]
    STORE --> UI
```

| Layer | Responsibility | Key Files |
| --- | --- | --- |
| **Web Frontend** | Overview, Benchmarks, Custom JSON/CSV Builder, Comparison, Traces, Reports, Settings | [App.jsx](frontend/src/App.jsx), [api.js](frontend/src/services/api.js), [styles.css](frontend/src/styles.css) |
| **API Boundary** | Token auth, `/api/datasets/parse`, rate/concurrency limits, run & compare endpoints | [api.py](backend/app/api.py), [main.py](backend/app/main.py) |
| **Execution Engine** | Provider-agnostic tool loop, schema cleanup, step/time budgets, checkpoints | [agent_engine.py](backend/app/agents/agent_engine.py) |
| **Provider Adapters** | Filtered model discovery, preflight + `AUTO` fallback, sanitized errors | [base.py](backend/app/providers/base.py), [groq_provider.py](backend/app/providers/groq_provider.py), [gemini_provider.py](backend/app/providers/gemini_provider.py) |
| **Simulation & Data** | SQLite schema, `support-v1` + `custom-v1` JSON/CSV seeder, Pydantic models & CRUD | [schema.sql](workflowbench/schema.sql), [seed.py](workflowbench/seed.py), [tickets.py](workflowbench/tickets.py), [models.py](workflowbench/models.py) |
| **Grading & Scoring** | Exact goal checks, preservation guards, FK integrity, `arena-1.0` weighted score | [grading.py](workflowbench/grading.py), [tasks.py](workflowbench/tasks.py), [scoring.py](backend/app/scoring.py) |
| **Storage & Hosting** | PostgreSQL / Supabase REST / atomic JSON store + combined Vercel Services routing | [storage.py](backend/app/storage.py), [001_arena_history.sql](migrations/001_arena_history.sql), [vercel.json](vercel.json) |

Deep-dive sequence diagrams and failure handling live in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## 🎯 Benchmark Tasks, Tools & Cloud Models

### 5 Built-in Tasks (`support-v1`)

| Task ID | Difficulty | Workflow | Checks |
| --- | --- | --- | ---: |
| `refund-escalation` | Easy | Find Rahul Mehta's delayed refund complaint and set priority to `urgent` | 1 |
| `order-assignment` | Easy | Find Aman Verma's unshipped order cancellation and assign to Meera Iyer | 1 |
| `upload-resolution` | Medium | Resolve Neha Rao's upload complaint and add an exact internal note by Arjun Rao | 2 |
| `billing-triage` | Medium | Set every open, unassigned billing ticket's priority to `urgent` | 2 |
| `duplicate-payment-workflow` | Medium | Assign Rahul Mehta's duplicate payment ticket to Priya Singh, set `high` + `pending`, and add an exact note | 4 |

### 8 Model-Visible Tools (Zero Shell / Raw SQL Access)

| Tool | Purpose |
| --- | --- |
| `search_tickets` | Search tickets by text query (`q`) and optional filters |
| `filter_tickets` | Filter tickets by category, status, and assignment |
| `get_ticket` | Read a single ticket's description and notes |
| `list_employees` | Look up employee IDs, names, and teams |
| `set_priority` | Change priority (`low`, `medium`, `high`, `urgent`) |
| `set_status` | Change status (`open`, `pending`, `resolved`) |
| `assign_ticket` | Assign a ticket to a valid employee ID |
| `add_note` | Append an authored internal/external note |

### Filtered Cloud Models

Model discovery filters out audio, TTS, image, guard/classifier, retired (`404`), `v1beta`-only (`400`), and quota/timeout-prone models so the dropdown focuses on reliable tool-calling models:

- **Groq:** `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`
- **Google Gemini:** `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`, `gemini-4-hydrogen`

---

## 📂 Custom JSON & CSV Datasets

From **Benchmarks → Use your own data & task**, you can benchmark models on your own records (`custom-v1`):

- **JSON Upload / Paste:** Supply `{ "customers": [...], "employees": [...], "tickets": [...], "notes": [...], "task": {...} }`.
- **CSV Upload / Paste:**
  - **Single Flat CSV:** Upload one `tickets.csv` (with `customer_name`, optional `assigned_employee_name`, `subject`, `description`, `category`, `status`, `priority`)—customers and employees are extracted automatically.
  - **Multi-Table CSVs:** Upload `customers.csv`, `employees.csv`, `tickets.csv`, and `notes.csv` separately.
- **Included Ready-to-Test Sample:** Try [examples/sample_support_tickets.csv](examples/sample_support_tickets.csv) (`6` tickets, `5` customers, `3` employees) or download **Sample JSON** / **Sample CSV** directly inside the UI.
- **Custom Grading Rules:** Choose the target ticket, expected priority/status/assignee, and optional required internal note in the UI builder.

---

## 📊 Evaluation & Reliability Scoring (`arena-1.0`)

- **Task Completion (`0–100%`):** Passed deterministic goal checks ÷ total goal checks.
- **Overall Pass (`success`):** Requires execution completion **and** all goal checks **and** all 6 preservation/SQLite integrity guards passing.
- **Experimental Reliability Formula:**

```text
Reliability = 0.40 × Task Completion
            + 0.20 × Tool Accuracy
            + 0.20 × Data Integrity
            + 0.10 × Execution Efficiency
            + 0.10 × Error Recovery
```

| Component | Weight | Formula |
| --- | ---: | --- |
| **Task Completion** | 40% | Passed goal checks / total goal checks |
| **Tool Accuracy** | 20% | Validated & successful tool calls / all executed calls |
| **Data Integrity** | 20% | Passing preservation & FK integrity guards / all guards |
| **Execution Efficiency** | 10% | `min(100, reference_calls / actual_calls × 100)` (`0` when no calls run) |
| **Error Recovery** | 10% | Failed calls immediately recovered on next call of same tool / failed calls (`100` if no errors) |

---

## 🚀 Quick Start

### 1. Use the Live App
1. Open **[https://agentops-arena.vercel.app](https://agentops-arena.vercel.app)**.
2. Request `ARENA_ACCESS_TOKEN` from the project owner.
3. Go to **Settings → Access token → Connect workspace**.
4. Pick a built-in task or upload your own JSON/CSV on **Benchmarks**, or race two models in **Model comparison**.

### 2. Run Locally (Python 3.12+ & Node.js 22.12+)

```powershell
# Install Python dependencies & create .env
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GROQ_API_KEY`, `GEMINI_API_KEY`, and a private `ARENA_ACCESS_TOKEN` inside `.env`.

```powershell
# Terminal 1 — FastAPI Backend
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

```powershell
# Terminal 2 — React Frontend
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173` and connect in **Settings**.

---

## 💻 CLI & API Reference

Both CLIs work directly from **VS Code's integrated terminal**, **PowerShell**, **Windows Terminal**, or any macOS/Linux shell (use `.venv/bin/python` instead of `.\.venv\Scripts\python.exe` on macOS/Linux).

### Option 1: Arena Cloud CLI (`backend.app.cli`) — Groq & Gemini

Use this to benchmark Groq or Gemini directly from your terminal or against the live Vercel backend:

```powershell
# 1. List available tool-capable models
.\.venv\Scripts\python.exe -m backend.app.cli --provider groq --list-models
.\.venv\Scripts\python.exe -m backend.app.cli --provider gemini --list-models

# 2. Run a benchmark locally (reads GROQ_API_KEY / GEMINI_API_KEY from .env)
.\.venv\Scripts\python.exe -m backend.app.cli --provider groq --model openai/gpt-oss-20b --task refund-escalation
.\.venv\Scripts\python.exe -m backend.app.cli --provider gemini --model gemini-3.5-flash-lite --task duplicate-payment-workflow --timeout 90

# 3. Run against your live Vercel deployment (only ARENA_ACCESS_TOKEN needed locally)
.\.venv\Scripts\python.exe -m backend.app.cli --api-url https://agentops-arena.vercel.app --provider groq --list-models
.\.venv\Scripts\python.exe -m backend.app.cli --api-url https://agentops-arena.vercel.app --provider gemini --model gemini-3.5-flash-lite --task refund-escalation
```

### Option 2: Local WorkflowBench CLI (`workflowbench`) — No Cloud Keys Required

Run scripted baseline recipes, local **Ollama** models, or practice support-ticket operations manually in your terminal:

```powershell
# Explore all subcommands & list tasks
.\.venv\Scripts\python.exe -m workflowbench --help
.\.venv\Scripts\python.exe -m workflowbench tasks

# Run the built-in scripted demo agent (no API key or LLM needed)
.\.venv\Scripts\python.exe -m workflowbench run refund-escalation --agent demo

# Inspect step-by-step trace and evaluation report
.\.venv\Scripts\python.exe -m workflowbench trace
.\.venv\Scripts\python.exe -m workflowbench report

# Run a local Ollama model (requires Ollama running locally)
.\.venv\Scripts\python.exe -m workflowbench run refund-escalation --agent ollama --model qwen2.5:3b

# Practice manually against a local SQLite database
.\.venv\Scripts\python.exe -m workflowbench seed
.\.venv\Scripts\python.exe -m workflowbench tickets --query Rahul
.\.venv\Scripts\python.exe -m workflowbench update 109 --priority urgent
.\.venv\Scripts\python.exe -m workflowbench evaluate refund-escalation
```

See [docs/WORKFLOWBENCH_ORIGINAL.md](docs/WORKFLOWBENCH_ORIGINAL.md) for the complete local CLI flag reference.

### REST Endpoints (`Authorization: Bearer ARENA_ACCESS_TOKEN` required except `/health`)

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Readiness & active storage mode |
| `GET` | `/api/tasks` | List built-in tasks (without private answers) |
| `GET` | `/api/providers` | Configured providers & filtered models |
| `POST` | `/api/datasets/parse` | Parse & validate JSON or CSV dataset + optional task |
| `POST` | `/api/benchmarks/run` | Execute built-in or custom benchmark run |
| `POST` | `/api/benchmarks/compare` | Compare 2 distinct provider/model selections |
| `GET` | `/api/benchmarks` | List recent runs (`limit` 1–500) |
| `GET` | `/api/benchmarks/{run_id}` | Full run record |
| `GET` | `/api/executions/{run_id}/trace` | Chronological tool calls |
| `GET` | `/api/executions/{run_id}/evaluation` | Deterministic checks & reliability breakdown |

### Environment Variables

| Variable | Scope | Purpose |
| --- | --- | --- |
| `GROQ_API_KEY` | Backend / CLI | Groq API credential |
| `GEMINI_API_KEY` | Backend / CLI | Google Gemini API credential |
| `ARENA_ACCESS_TOKEN` | Backend / UI / CLI | Shared workspace access gate |
| `ARENA_API_URL` | CLI | Optional default deployed API URL |
| `DATABASE_URL` | Backend / CLI | Optional PostgreSQL URL (highest storage priority) |
| `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` | Backend / CLI | Optional Supabase REST history storage |
| `FRONTEND_URL` | Backend | Allowed CORS origin (default `http://localhost:5173`) |
| `ARENA_DATA_DIR` | Backend / CLI | Snapshot & JSON history path (auto `/tmp/agentops-arena` on Vercel) |
| `VITE_API_URL` | Frontend | Leave unset for same-origin Vercel deployment |

---

## 📁 Full Project Structure

```text
WorkflowBench/
├── frontend/
│   ├── public/favicon.svg                  # Arena icon
│   ├── src/
│   │   ├── App.jsx                         # Overview, Benchmarks, Custom JSON/CSV UI, Comparison, Traces, Reports, Settings
│   │   ├── main.jsx                        # Router bootstrap
│   │   ├── styles.css                      # Responsive dark-theme styling
│   │   └── services/api.js                 # API client, Bearer auth, JSON/CSV export, session cache
│   ├── tests/workspace.spec.js             # Playwright E2E tests
│   ├── package.json                        # React 19, Vite 8, Recharts, Playwright
│   ├── vite.config.js                      # Local /api & /health proxy to :8000
│   └── vercel.json                         # Standalone SPA rewrites
├── backend/
│   ├── app/
│   │   ├── agents/agent_engine.py          # Bounded tool loop, schema cleanup, trace.jsonl checkpoints
│   │   ├── providers/
│   │   │   ├── base.py                     # Provider contract, preflight + AUTO fallback, sanitized error mapping
│   │   │   ├── groq_provider.py            # Groq SDK adapter & model filter
│   │   │   └── gemini_provider.py          # Google Gen AI SDK adapter & model filter
│   │   ├── api.py                          # FastAPI routes, /api/datasets/parse, access gate, rate/concurrency limits
│   │   ├── cli.py                          # Direct & remote cloud CLI
│   │   ├── config.py                       # Settings & Vercel /tmp path handling
│   │   ├── main.py                         # ASGI entrypoint (backend.app.main:app)
│   │   ├── scoring.py                      # arena-1.0 reliability score calculator
│   │   └── storage.py                      # PostgreSQL / Supabase REST / atomic FileStore
│   ├── tests/                              # test_api.py, test_engine.py, test_providers.py, test_vercel.py
│   └── requirements.txt                    # Production Python dependencies
├── workflowbench/
│   ├── __main__.py / cli.py                # Original local CLI (manual, demo, Ollama)
│   ├── api.py                              # Original local-practice API factory
│   ├── agent_tools.py                      # ToolExecutor, Pydantic schemas, action records
│   ├── demo_agent.py                       # Scripted deterministic reference recipes
│   ├── llm_agent.py / ollama_provider.py   # System prompt & legacy Ollama transport
│   ├── database.py / schema.sql            # SQLite schema & connection utilities
│   ├── seed.py                             # support-v1 dataset + custom JSON/CSV normalizer & parser
│   ├── environment.py                      # Transactional reset
│   ├── models.py                           # Strict Pydantic domain models
│   ├── tickets.py                          # TicketService CRUD operations
│   ├── task_catalog.json                   # Built-in 5 benchmark tasks
│   ├── tasks.py                            # Catalog & custom task validation
│   ├── grading.py                          # Final-state checks & preservation/FK integrity guards
│   └── reports.py / storage.py             # Local JSON evaluation & report helpers
├── examples/
│   └── sample_support_tickets.csv          # Ready-to-upload 6-ticket sample CSV dataset
├── migrations/
│   └── 001_arena_history.sql               # Supabase arena_runs table & RLS policy
├── docs/
│   ├── ARCHITECTURE.md                     # Sequence diagrams & scoring methodology
│   ├── PIPELINES.md                        # Deployment & CI/CD pipeline guide
│   ├── MIGRATION.md                        # Migration report & evidence
│   ├── WORKFLOWBENCH_ORIGINAL.md           # Original WorkflowBench docs
│   └── images/                             # SVG banner/diagrams + UI screenshots
├── tests/                                  # Original WorkflowBench test suite
├── vercel.json                             # Unified React + FastAPI Vercel Services routing
├── render.yaml                             # Optional Render backend blueprint
├── .env.example                            # Environment variable template (no secrets)
└── NOTICE                                  # Upstream attribution
```

---

## ✅ Verification & Deployment Pipeline

```mermaid
flowchart LR
    DEV["Code & UI Edits"] --> TEST["pytest tests backend/tests (190 passed)"]
    TEST --> BUILD["npm run build (Vite SPA)"]
    BUILD --> INSPECT["npx vercel project inspect"]
    INSPECT --> DEPLOY["npx vercel deploy --prod"]
    DEPLOY --> LIVE["Live Verification on agentops-arena.vercel.app"]
```

| Check | Result | Command |
| --- | --- | --- |
| **Python Suite** (`tests` + `backend/tests`) | **190 passed** | `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests backend/tests` |
| **Frontend Production Build** | **Passed** | `cd frontend && npm run build` |
| **Playwright E2E Checks** | Available | `cd frontend && npm run test:e2e` *(requires local servers + `.env` token + saved history)* |
| **Vercel Production Deploy** | **READY** | `npx vercel deploy --prod` → [agentops-arena.vercel.app](https://agentops-arena.vercel.app) |

See [docs/PIPELINES.md](docs/PIPELINES.md) for Supabase setup, rollback steps, and Render deployment.

---

## 🗺 Roadmap & Everything That Can Be Added

| Area | Current State | What Can Be Added Next |
| --- | --- | --- |
| **Public Access & BYOK** | Single `ARENA_ACCESS_TOKEN` locks all API routes | **Public read-only browsing + Bring Your Own Key (BYOK)** so visitors can view results freely and run tests with their own Groq/Gemini key |
| **User Accounts** | Shared workspace | **Supabase Auth** (Google/GitHub/Email signup), private per-user histories, and per-user quotas |
| **Durable Cloud Storage** | Ephemeral `/tmp` JSON on Vercel unless Supabase is configured | Enable **Supabase PostgreSQL** via [001_arena_history.sql](migrations/001_arena_history.sql) + save & share custom datasets in the cloud |
| **Full Suite & Leaderboard** | 1 task per run, 1 trial per model in comparison | **"Run All 5 Tasks"**, **Repeat N Trials (Pass@N)** for statistical confidence, and a **Model Leaderboard** |
| **Richer Custom Tasks & Domains** | Support-ticket schema; 1 target ticket in UI builder | Multi-ticket UI task builder, saved templates, plus **new domains** (E-commerce Orders, HR Onboarding, IT Helpdesk) |
| **Real-Time Live Streaming** | Synchronous HTTP call until completion | **SSE / WebSocket live streaming** to watch each tool call execute step by step + background job queue |
| **Cost Estimation** | `cost: null` | Per-1M-token **model pricing table** to track run cost and cost-per-passed-task |
| **Automated CI/CD** | Manual local tests + `vercel deploy --prod` | **GitHub Actions** pipeline running `pytest`, `vite build`, secret scans, and auto-deploying on `main` |

---

## 📜 Project Lineage & Attribution

AgentOps Arena extends **WorkflowBench**. Project attribution is preserved in [NOTICE](NOTICE) and [docs/WORKFLOWBENCH_ORIGINAL.md](docs/WORKFLOWBENCH_ORIGINAL.md).
