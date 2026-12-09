# WorkflowBench

**A CLI-first environment for testing whether AI agents can complete realistic support-ticket workflows.**

Give an agent a task such as "Find Rahul Mehta's delayed refund and make it urgent."
WorkflowBench provides a fictional support application, lets the agent operate it
through validated tools, and checks the saved database to decide whether it succeeded.

The result includes a task score, preservation checks, and a trace of the agent's
actions. A model saying "Done" is only a response; the saved records determine the grade.

The project uses **Python, SQLite, FastAPI, Typer, and Rich**, with an optional
**Ollama integration through the AI SDK for Python**. It runs from the terminal;
the HTTP API is optional.

## Contents

- [What the project does](#what-the-project-does)
- [How the AI works](#how-the-ai-works)
- [Quick start](#quick-start)
- [Complete a task manually](#complete-a-task-manually)
- [Run a local AI agent](#run-a-local-ai-agent)
- [Available tasks](#available-tasks)
- [How grading works](#how-grading-works)
- [Command reference](#command-reference)
- [Databases, reports, and traces](#databases-reports-and-traces)
- [Optional HTTP API](#optional-http-api)
- [Configuration](#configuration)
- [Tests](#tests)
- [Project structure](#project-structure)
- [Add a task](#add-a-task)
- [Troubleshooting](#troubleshooting)
- [Scope and limitations](#scope-and-limitations)

## What the project does

WorkflowBench combines three parts:

| Part | What it provides |
| --- | --- |
| Support environment | Customers, employees, tickets, and notes stored in SQLite |
| Task runner | A fresh dataset for each automatic attempt, tools, execution limits, and an action log |
| Evaluator | Exact checks of the final database state and JSON reports explaining success or failure |

The versioned sample dataset, `support-v1`, contains **8 customers, 4 employees,
20 tickets, and 6 internal notes**. The people, companies, and tickets are fictional;
email addresses use `example.com`. Fixed starting IDs and timestamps make attempts comparable.

You can use the environment in three ways:

| Mode | Who decides the actions? | How to use it |
| --- | --- | --- |
| Manual practice | You | Search, update, add notes, then evaluate |
| Scripted demo | A predefined Python recipe | `run TASK_ID --agent demo` |
| Local AI agent | A model running through Ollama | `run TASK_ID --agent ollama` |

The scripted demo demonstrates the complete integration without a model download.
Ollama mode lets a real model choose its own actions.

This project demonstrates workflow simulation, tool-based agent execution,
repeatable datasets, and evaluation of model capability and reliability.

## How the AI works

**The model chooses an action; Python executes it; SQLite stores the result;
the evaluator checks the outcome.**

For example, an agent handling a refund complaint might:

1. Read the task instructions and the descriptions of its available tools.
2. Call `search_tickets` with a short customer name or complaint keyword.
3. Read the returned records and select the relevant ticket.
4. Inspect that ticket with `get_ticket`.
5. Request `set_priority` with the ticket ID and `urgent`.
6. Read the tool result, continue if necessary, and finish with a summary.
7. Receive a grade based on the final saved state.

```mermaid
flowchart TD
    Task["Public task instructions"] --> Runner["Start a fresh attempt"]
    Runner --> DB[("Seeded SQLite database")]
    Runner --> Agent["Scripted demo or Ollama agent"]
    Agent --> Tools["Validated ticket tools"]
    Tools --> DB
    Tools -->|Results and errors| Agent
    DB -->|After execution| Grader["Final-state evaluator"]
    Grader --> Output["Task score, checks, and saved report"]
    Tools --> Trace["Saved action trace"]
```

In Ollama mode, the model is given eight tools:

| Tool | Purpose |
| --- | --- |
| `search_tickets` | Find tickets by short text queries |
| `filter_tickets` | Find tickets by category, status, and assignment conditions |
| `get_ticket` | Inspect a ticket and its notes |
| `list_employees` | Look up employee names and IDs |
| `set_priority` | Change one ticket's priority |
| `set_status` | Change one ticket's status |
| `assign_ticket` | Assign a ticket to an employee |
| `add_note` | Append an authored internal or public note |

Python validates arguments before executing operations. Tool results and recoverable
errors go back to the model so it can decide what to do next.

The model receives public task instructions. Expected results used by the grader
are excluded from its messages, and its tools provide no raw SQL, file access,
shell execution, reset, or self-grading operations.

The AI SDK manages the agent loop. A native Ollama transport sends model requests
to the local Ollama server. The project uses an already-trained model; it does
not train or fine-tune one.

## Quick start

### 1. Install the dependencies

Use **Python 3.12**, the version used for development and verification.
Open PowerShell in the repository root, where this README and `requirements.txt` are located.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

These commands create an isolated Python environment and install the project dependencies.
Activation is optional because the commands use that environment's Python directly.

For shorter commands, define this PowerShell function:

```powershell
function wb { & .\.venv\Scripts\python.exe -m workflowbench @args }
```

`wb` is a shortcut for `.\.venv\Scripts\python.exe -m workflowbench`.
It forwards the arguments you type to the Python CLI. Define it again in a new
PowerShell session and run it from the repository root. The repository does not
currently install a standalone `wb` executable.

### 2. Explore the sample application

```powershell
wb seed
wb stats
wb tickets --query Rahul
wb show 104
wb tasks
wb task duplicate-payment-workflow
```

- `seed` creates the sample database. Repeating it preserves existing edits.
- `stats` shows record counts and ticket distributions.
- `tickets` searches the sample tickets.
- `show` displays one ticket, including its description and notes.
- `tasks` lists the available challenges.
- `task` displays one challenge's instructions.

### 3. Run the complete scripted demo

```powershell
wb run duplicate-payment-workflow --agent demo
wb trace
wb report
```

The first command creates a fresh database, executes a predefined workflow, and
grades the result. It requires neither Ollama nor an API key. The expected result
is **PASS with 100% (4/4 task checks)** and passing preservation checks.

`trace` shows the most recent run's actions and results.
`report` displays the most recent saved evaluation without executing anything again.

## Complete a task manually

Use a separate database for practice:

```powershell
wb seed --db data/practice.db
wb reset --db data/practice.db
wb task duplicate-payment-workflow
wb tickets --query Rahul --db data/practice.db
wb show 104 --db data/practice.db
wb employees --db data/practice.db
```

`reset` asks for confirmation before discarding edits in the selected sample database.
Accept it when you want to start this exercise from the original dataset.

The duplicate-payment task requires ticket 104 to be assigned to Priya Singh
(employee 1), set to high priority, and marked pending, with one exact internal note:

```powershell
wb update 104 --priority high --status pending --assign 1 --db data/practice.db
wb note 104 --employee 1 --body "Invoice review requested." --db data/practice.db
wb show 104 --db data/practice.db
wb evaluate duplicate-payment-workflow --db data/practice.db
```

`update` saves only the supplied fields. `note` appends a new note and defaults
to internal visibility. Adding `--public` marks a note public inside the fictional
application; no message is sent outside the application.

`evaluate` checks the selected database as it currently exists. It does not
complete the task for you. Evaluating an untouched dataset normally gives 0%
because none of the requested changes have been made.

To repeat a manual exercise, reset first. Adding the same required note twice
causes the duplicate-note checks to fail. For an intentional, noninteractive reset:

```powershell
wb reset --db data/practice.db --yes
```

Reset restores original sample records and retains saved report and run history.

## Run a local AI agent

### 1. Install the optional Python integration

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-llm.txt
```

This includes the base dependencies and the pinned `ai==0.10.4` integration.

### 2. Start Ollama and check the model

Install [Ollama](https://ollama.com/) if needed. Open the Ollama application,
or run the following command in a separate terminal if its server is not running:

```powershell
ollama serve
```

Check the downloaded models:

```powershell
ollama list
```

The default model is `qwen2.5:3b`. If it is absent, download it:

```powershell
ollama pull qwen2.5:3b
```

A tool-calling model is required. Downloading weights uses disk space, and running
the model uses RAM and potentially GPU memory.

### 3. Execute a task

```powershell
wb run refund-escalation --agent ollama --model qwen2.5:3b --db data/practice.db
wb trace --db data/practice.db
```

The model receives the refund task and chooses its own tool calls. The runner
records those calls and grades the resulting database automatically.

Defaults are **20 tool calls** and **180 seconds** for an Ollama attempt.
To change them:

```powershell
wb run refund-escalation --agent ollama --max-steps 30 --timeout 300 --db data/practice.db
```

A status of `completed` means the model finished responding. The separate
**PASS/FAIL result** tells you whether it completed the task correctly.

The native transport uses non-streaming Ollama responses for compatibility with
older servers. Each model request uses temperature 0, an 8,192-token context, and
a maximum of 512 output tokens. These settings do not guarantee correct decisions.

During local verification, `qwen2.5:3b` completed the refund task with a 100%
score and all preservation checks passing. Smaller-model attempts also produced
invented IDs or claimed updates without write calls; those attempts correctly
failed. This is evidence for individual attempts, rather than a success-rate benchmark.

To unload the model from memory while retaining its downloaded files:

```powershell
ollama stop qwen2.5:3b
```

## Available tasks

All tasks start from the `support-v1` dataset.

| Task ID | Difficulty | Required workflow | Goal checks |
| --- | --- | --- | --- |
| `refund-escalation` | Easy | Find Rahul's delayed refund and set its priority to urgent | 1 |
| `order-assignment` | Easy | Assign Aman's unshipped-order cancellation to Meera Iyer | 1 |
| `upload-resolution` | Medium | Resolve Neha's upload complaint and add an exact internal note by Arjun Rao | 2 |
| `billing-triage` | Medium | Set every open, unassigned billing ticket to urgent | 2 |
| `duplicate-payment-workflow` | Medium | Change assignment, priority, and status, then add an exact internal note | 4 |

Use `wb task TASK_ID` to read the complete instructions, including required note text.

## How grading works

The evaluator compares the final database with the task definition and the
versioned starting dataset. Its checks are deterministic for the same task and state.

**Task score:**

```text
Task score = passed goal checks / total goal checks × 100
Overall PASS = all goal checks pass AND all preservation/integrity checks pass
```

For the duplicate-payment workflow, each of its four goals contributes 25%:

| Goal | Expected saved value |
| --- | --- |
| Status | `pending` |
| Priority | `high` |
| Assignment | Employee 1, Priya Singh |
| New note | Exactly one internal note by employee 1: `Invoice review requested.` |

Preservation and integrity checks require:

- Existing customers and employees to remain unchanged.
- Existing tickets to remain present, with changes restricted to the task's allowed fields.
- Existing notes to remain unchanged.
- New notes to match the required ticket, author, text, and visibility, with no extras or duplicates.
- SQLite integrity and valid foreign-key relationships.

Normal `updated_at` changes on target tickets are allowed. Preservation checks
add no score points, but every one must pass for an overall PASS. A 100% task
score can therefore still produce FAIL if the attempt also changes unrelated records.

Evaluation reads a consistent snapshot without changing application records.
Reports include expected and actual values, failure details, UTC timestamps,
seed/grader versions, and SHA-256 fingerprints of the task and evaluated state.

## Command reference

The examples use the `wb` PowerShell shortcut defined in [Quick start](#quick-start).
Use `wb --help` or `wb COMMAND --help` for available arguments.

| Command | What it does |
| --- | --- |
| `seed` | Create sample data; preserve an already seeded dataset and its edits |
| `stats` | Show table counts and ticket distributions |
| `tickets` | Search, filter, and paginate tickets |
| `show TICKET_ID` | Read a ticket and its notes |
| `update TICKET_ID` | Save supplied priority, status, or assignment changes |
| `note TICKET_ID` | Append a note using `--employee` and `--body` |
| `customers` | List customers and IDs |
| `employees` | List employees, IDs, and teams |
| `tasks` | List the task catalog |
| `task TASK_ID` | Read public task instructions |
| `reset` | Restore original sample records after confirmation |
| `evaluate TASK_ID` | Grade current state and save an evaluation |
| `reports` | List saved evaluations |
| `report [REPORT_ID]` | Read a saved evaluation; defaults to the latest |
| `run TASK_ID` | Execute and grade a fresh attempt; defaults to `--agent demo` |
| `runs` | List saved attempts |
| `trace [RUN_ID]` | Read an attempt's actions and grade; defaults to the latest |

Options belong after the command. All listed commands support `--json`.
Database commands support `--db PATH`; `tasks` and `task` do not need a database.
Run/report IDs accept full IDs or unique prefixes of at least eight hexadecimal characters.

### Search and editing examples

```powershell
wb tickets --query Rahul --status open
wb tickets --category billing --unassigned
wb tickets --employee 1 --limit 5 --offset 0
wb update 104 --unassign
```

Search options include `--query` (or `-q`), `--status`, `--priority`,
`--category`, `--customer`, `--employee`, `--unassigned`, `--limit`, and `--offset`.
Filters combine with AND. Text queries match literal substrings across ticket
subjects/descriptions and customer names/emails/companies. Short queries work best.
Pagination defaults to 20 records and allows a maximum page size of 100.

| Field | Accepted values |
| --- | --- |
| Status | `open`, `pending`, `resolved` |
| Priority | `low`, `medium`, `high`, `urgent` |
| Category filter | `billing`, `account`, `orders`, `technical`, `general` |

`--assign ID` assigns an employee; `--unassign` clears the assignment.
Combining both is rejected. Ticket subject, description, and category are not editable through these commands.

### JSON output and exit codes

```powershell
wb tickets --query Rahul --json
wb evaluate refund-escalation --db data/practice.db --json
wb trace --db data/practice.db --json
```

JSON output goes to stdout and errors go to stderr. A failed evaluation or run
still returns its JSON result when a report can be produced.

| Exit code | Meaning |
| --- | --- |
| `0` | Successful command; a passing evaluation/run |
| `1` | Missing task/record, database/runtime error, or aborted confirmation |
| `2` | Invalid command input |
| `3` | Evaluation failed, or an agent run did not succeed |

Reading an existing failed result with `report` or `trace` returns 0 because
the saved-result lookup succeeded. For noninteractive JSON reset, supply both
`--yes` and `--json`.

## Databases, reports, and traces

**Manual commands and automatic runs use different database behavior.**

| Operation | Meaning of `--db data/practice.db` |
| --- | --- |
| `seed`, `show`, `update`, `note`, `reset`, `evaluate` | Operate directly on `data/practice.db` |
| `run` | Use that filename to group artifacts; create a separate fresh database for execution |
| `runs`, `trace`, `reports`, `report` | Read saved history grouped under that filename |

Automatic attempts always start fresh, even if the selected manual database has
already been changed. A manual database does not have to exist before `run`.

For example:

```text
data/
├── practice.db                         # Manual practice state
├── practice.db.reports/
│   └── <report_id>.json                 # Saved evaluation
└── practice.db.runs/
    ├── <run_id>.json                    # Task, model, actions, status, evaluation
    └── <run_id>/
        └── environment.db              # Actual database used by this attempt
```

After an automatic run, `show 109 --db data/practice.db` still reads the manual
database. Inspect the run with `trace`, or pass the `Run environment` path
printed by the runner to `show --db`.

Keep the same `--db` when viewing history:

```powershell
wb runs --db data/practice.db --limit 10
wb trace --db data/practice.db
wb reports --db data/practice.db --limit 10
wb report --db data/practice.db
```

Traces record tool names, arguments, results/errors, timestamps, and durations.
The latest report may come from either a manual evaluation or an automatic run.
Reports are saved atomically. Reset retains history; generated databases and
histories under `data/` are ignored by Git.

The default database is `data/workflowbench.db`, anchored to the repository root.
Custom relative paths are resolved from the current working directory.

## Optional HTTP API

The CLI and agent tools call the shared `TicketService` directly, so neither
requires the FastAPI server. Start it when you want to explore HTTP operations:

```powershell
wb seed
.\.venv\Scripts\python.exe -m uvicorn workflowbench.api:app --host 127.0.0.1 --port 8000
```

Keep that terminal open. Visit [interactive API documentation](http://127.0.0.1:8000/docs)
or [health status](http://127.0.0.1:8000/health). Stop the server with Ctrl+C.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health` | Check application database availability |
| GET | `/customers` | List customers |
| GET | `/employees` | List employees |
| GET | `/tickets` | Search and paginate tickets |
| GET | `/tickets/{ticket_id}` | Read a ticket and notes |
| PATCH | `/tickets/{ticket_id}` | Update priority, status, or assignment |
| POST | `/tickets/{ticket_id}/notes` | Append a note |

Search query parameters are `q`, `status`, `priority`, `category`, `customer_id`,
`assigned_employee_id`, `unassigned`, `limit`, and `offset`.
Responses include `items`, `total`, `limit`, and `offset`; `total` counts all
matches before pagination.

Example requests from a second PowerShell terminal:

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/tickets?q=Rahul&status=open'

$ticketUpdate = @{ priority = 'urgent' } | ConvertTo-Json
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/tickets/109' -Method Patch -ContentType 'application/json' -Body $ticketUpdate
```

PATCH accepts only supplied fields. Setting `assigned_employee_id` to JSON
`null` clears an assignment. Note creation accepts `employee_id`, `body`, and
optional `is_internal` (default `true`).

The API returns 404 for a missing ticket, 422 for invalid inputs or employees,
503 for an unavailable database, and 409 for a database constraint violation.
Starting the server does not seed a database.

## Configuration

| Setting | Default | Scope |
| --- | --- | --- |
| CLI `--db PATH` | Repository's `data/workflowbench.db` | Selected manual database or history grouping |
| `WORKFLOWBENCH_DB` | Repository's `data/workflowbench.db` | HTTP API database; set before starting the server |
| `WORKFLOWBENCH_OLLAMA_MODEL` | `qwen2.5:3b` | Ollama model; explicit `--model` takes precedence |
| `WORKFLOWBENCH_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama server; a trailing `/v1` is accepted |
| `run --max-steps` | `20` | Maximum tool calls; accepted range 1–100 |
| `run --timeout` | `180` seconds | Ollama attempt timeout; accepted range 1–600 |

Set environment variables in PowerShell with `$env:NAME = 'value'`.
`.env` files are not loaded automatically.

The HTTP API uses port **8000**; Ollama uses port **11434**.
When the API uses a custom database, give the CLI the same path with `--db`
to inspect or edit those same records.

## Tests

Run the test suite from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The suite covers deterministic seeding, transactions and resets, CLI/API behavior,
task validation, exact grading, preservation checks, saved histories, isolated
agent attempts, tool-call limits, and failure recovery.

Install `requirements-llm.txt` to include the optional AI SDK and Ollama transport
tests; those tests use fake models and mocked HTTP responses. Tests do not require
a live Ollama server, downloaded model, or external API key. Optional SDK tests
are skipped when that dependency is absent.

Passing software tests and an agent's task score measure different things:
tests check the program's behavior; task scores check a particular agent attempt.

## Project structure

```text
workflowbench/
├── __main__.py          # python -m workflowbench entry point
├── cli.py               # Terminal commands and output
├── api.py               # Optional FastAPI endpoints
├── models.py            # Input validation and response models
├── tickets.py           # Shared support-ticket operations
├── database.py          # SQLite connections and inspection
├── schema.sql           # Tables, constraints, and relationships
├── seed.py              # Fictional, versioned starting dataset
├── environment.py       # Transactional reset
├── task_catalog.json    # Instructions and expected results
├── tasks.py             # Catalog validation and public task views
├── agent_tools.py       # Validated operations, budgets, and action records
├── demo_agent.py        # Predefined workflow recipes
├── llm_agent.py         # SDK agent loop and model-facing tools
├── ollama_provider.py   # Native Ollama transport
├── runner.py            # Fresh attempts, execution, and run history
├── grading.py           # Final-state checks and scoring
├── reports.py           # Evaluation history
└── storage.py           # Atomic JSON publication
tests/                   # Automated checks
data/                    # Generated databases and histories
requirements.txt         # Base dependencies
requirements-llm.txt     # Base dependencies plus the optional AI SDK
```

## Add a task

1. Add an entry to `workflowbench/task_catalog.json` with a unique ID, title,
   difficulty, and clear instructions.
2. Specify `expected_tickets` using seed ticket IDs and the exact field changes.
   Add `required_notes` when the task requires an exact authored note.
3. Keep the catalog compatible with the seed version. Targets and employees must
   exist, and the task must require an actual change.
4. Run `wb tasks` to load and validate the catalog, then add meaningful grading
   coverage in `tests/`.
5. Add a recipe to `demo_agent.py` if the new task should support `--agent demo`.

A catalog entry makes the task available to manual practice and the generic
Ollama agent. Scripted demos require their own explicit implementation.
The catalog contains evaluator answers for reproducibility; public task output
and model messages omit that grading configuration.

## Troubleshooting

| Symptom | Explanation and action |
| --- | --- |
| `wb` is not recognized | Define the PowerShell shortcut again, or use the full Python module command |
| Database unavailable | Run `seed` for manual practice and confirm the selected `--db` path |
| Browser shows `{"detail":"Not Found"}` at port 8000 | There is no homepage at `/`; open `/docs` or `/health` |
| Ollama connection fails | Ensure the Ollama server is running and the configured URL is correct |
| `ollama serve` says the address is already in use | An existing Ollama server may already be running; check `ollama list` |
| Model is unavailable | Check its exact tag with `ollama list`, or download the intended tool-calling model |
| Agent says it finished but gets 0% | Read `trace`; a summary alone does not change records |
| Model invents a ticket ID | Inspect the trace; the agent needs to discover real IDs through search |
| A text search finds nothing | Try a shorter name or keyword; search is literal substring matching |
| `show` appears unchanged after `run` | Automatic runs use their own database; inspect the saved trace and run environment |
| Saved history is missing | Use the same `--db` grouping used for the original run or evaluation |
| A task with a required note fails after retrying | Reset before a manual retry to avoid duplicate notes |
| Run reaches its tool-call or time limit | Review its trace before adjusting `--max-steps` or `--timeout` |

## Scope and limitations

- This is an evaluation environment using existing models. Reinforcement-learning
  training and fine-tuning are outside its current implementation.
- Automatic attempts use separate SQLite databases. Tool execution is trusted
  Python code in the host process; this does not provide an operating-system
  sandbox for arbitrary model-generated code.
- The evaluator checks final state. It cannot detect an intermediate change that
  was later reverted.
- The five tasks cover a small support domain. Broader capability claims require
  more tasks, repeated attempts, and documented model configurations.
- Local model reliability and performance depend on the model and available hardware.
  The scripted demo's predefined actions are separate from AI decision-making.
- The HTTP API is intended for local use and has no authentication or multi-user access controls.
- The current model integration supports Ollama. Hosted API providers are not integrated.

Integration references: [AI SDK for Python](https://ai-python.dev/docs) and
[Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling).
