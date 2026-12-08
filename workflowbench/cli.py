"""Operate the support environment from a terminal without an API server."""

import json
import sqlite3
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Annotated, Iterator, Never

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table
from rich.text import Text

from workflowbench.database import DEFAULT_DB_PATH, database_summary
from workflowbench.agent_tools import ActionRecord
from workflowbench.environment import reset_database
from workflowbench.grading import EvaluationReport, evaluate_task
from workflowbench.models import NoteCreate, NoteRead, TicketDetail, TicketPage, TicketSearch, TicketUpdate
from workflowbench.seed import seed_database
from workflowbench.reports import ReportStore, report_summary
from workflowbench.runner import DEFAULT_OLLAMA_MODEL, RunRecord, RunStore, run_task
from workflowbench.tasks import TaskNotFound, get_task, load_catalog, public_task
from workflowbench.tickets import InvalidOperation, RecordNotFound, TicketService

app = typer.Typer(
    help="A support-ticket environment for evaluating AI agents.",
    invoke_without_command=True,
)
console = Console()
error_console = Console(stderr=True)
DbPath = Annotated[Path, typer.Option("--db", help="Path to the SQLite database.")]
JsonOutput = Annotated[bool, typer.Option("--json", help="Print the result as JSON.")]
TicketId = Annotated[int, typer.Argument(min=1, help="ID of the ticket to operate on.")]


class AgentName(str, Enum):
    demo = "demo"
    ollama = "ollama"


@app.callback()
def welcome(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand is None:
        console.print("[bold green]WorkflowBench setup is ready.[/bold green]")
        console.print("Use --help for commands, or seed to create the sample dataset.")


def fail(message: object, code: int = 1) -> Never:
    error_console.print(f"Error: {message}", style="red", markup=False)
    raise typer.Exit(code=code)


@contextmanager
def command_errors() -> Iterator[None]:
    """Keep errors on stderr and leave stdout available for JSON results."""
    try:
        yield
    except ValidationError as error:
        reasons = []
        for detail in error.errors(include_url=False, include_context=False, include_input=False):
            field = ".".join(str(part) for part in detail["loc"]) or "request"
            reasons.append(f"{field}: {detail['msg']}")
        fail("; ".join(reasons), code=2)
    except InvalidOperation as error:
        fail(error, code=2)
    except (RecordNotFound, TaskNotFound) as error:
        fail(error)
    except sqlite3.OperationalError:
        fail("Database unavailable. Run seed first, check --db, or retry if it is busy.")
    except (sqlite3.Error, OSError, ValueError) as error:
        fail(error)


def emit_json(value: object) -> None:
    # Use plain output: terminal-width wrapping must not alter machine-readable JSON.
    typer.echo(json.dumps(value, indent=2))


def show_table(title: str, columns: list[tuple[str, str]], records: list[dict]) -> None:
    table = Table(title=title)
    for label, _ in columns:
        table.add_column(label)
    for record in records:
        table.add_row(*(Text(str(record[key])) for _, key in columns))
    console.print(table)


def show_counts(counts: dict[str, int]) -> None:
    show_table("Dataset records", [("Table", "table"), ("Records", "count")],
               [{"table": table, "count": count} for table, count in counts.items()])


def show_ticket(ticket: dict) -> None:
    console.print(f"Ticket #{ticket['id']}: {ticket['subject']}", style="bold", markup=False)
    fields = (
        ("Customer", f"{ticket['customer_name']} (ID {ticket['customer_id']})"),
        ("Category", ticket["category"]),
        ("Status", ticket["status"]),
        ("Priority", ticket["priority"]),
        ("Assigned to", ticket["assigned_employee_name"] or "Unassigned"),
        ("Description", ticket["description"]),
        ("Created", ticket["created_at"]),
        ("Updated", ticket["updated_at"]),
    )
    for label, value in fields:
        console.print(f"{label}: {value}", markup=False)
    console.print(f"Notes: {len(ticket['notes'])}")
    for note in ticket["notes"]:
        show_note(note)


def show_note(note: dict) -> None:
    visibility = "internal" if note["is_internal"] else "public"
    console.print(
        f"  Note #{note['id']} by {note['employee_name']} ({visibility}) at {note['created_at']}",
        markup=False,
    )
    console.print(f"  {note['body']}", markup=False)


@app.command()
def seed(db: DbPath = DEFAULT_DB_PATH, json_output: JsonOutput = False) -> None:
    """Create validated fictional sample data without overwriting records."""
    with command_errors():
        created, counts = seed_database(db)
    if json_output:
        emit_json({"created": created, "database": str(db.resolve()), "counts": counts})
        return
    console.print("Sample dataset created." if created else "Already seeded; records preserved.")
    console.print(f"Database: {db.resolve()}", markup=False)
    show_counts(counts)


@app.command()
def stats(db: DbPath = DEFAULT_DB_PATH, json_output: JsonOutput = False) -> None:
    """Show record counts and ticket status and priority distributions."""
    with command_errors():
        summary = database_summary(db)
    if json_output:
        emit_json(summary)
        return
    show_counts(summary["counts"])
    for label, key in (("Status", "by_status"), ("Priority", "by_priority")):
        console.print(f"{label}: " + ", ".join(
            f"{name}={count}" for name, count in summary[key].items()
        ))


@app.command()
def tickets(
    query: Annotated[str | None, typer.Option("--query", "-q", help="Search ticket/customer text.")] = None,
    status: Annotated[str | None, typer.Option(help="open, pending, or resolved.")] = None,
    priority: Annotated[str | None, typer.Option(help="low, medium, high, or urgent.")] = None,
    category: Annotated[str | None, typer.Option(help="billing, account, orders, technical, or general.")] = None,
    customer: Annotated[int | None, typer.Option(min=1, help="Filter by customer ID.")] = None,
    employee: Annotated[int | None, typer.Option(min=1, help="Filter by assigned employee ID.")] = None,
    unassigned: Annotated[bool, typer.Option("--unassigned", help="Only tickets without an assignee.")] = False,
    limit: Annotated[int, typer.Option(min=1, max=100, help="Maximum records on this page.")] = 20,
    offset: Annotated[int, typer.Option(min=0, help="Number of matching records to skip.")] = 0,
    db: DbPath = DEFAULT_DB_PATH,
    json_output: JsonOutput = False,
) -> None:
    """Search, combine filters, and paginate support tickets."""
    with command_errors():
        filters = TicketSearch(
            q=query, status=status, priority=priority, category=category,
            customer_id=customer, assigned_employee_id=employee, unassigned=unassigned,
            limit=limit, offset=offset,
        )
        page = TicketPage.model_validate(TicketService(db).search(filters)).model_dump(mode="json")
    if json_output:
        emit_json(page)
        return
    records = [dict(ticket, assigned_to=ticket["assigned_employee_name"] or "Unassigned")
               for ticket in page["items"]]
    show_table("Support tickets", [
        ("ID", "id"), ("Customer", "customer_name"), ("Subject", "subject"),
        ("Status", "status"), ("Priority", "priority"), ("Assigned to", "assigned_to"),
    ], records)
    console.print(f"Showing {len(records)} of {page['total']} matching tickets (offset {offset}).")


@app.command()
def show(ticket_id: TicketId, db: DbPath = DEFAULT_DB_PATH, json_output: JsonOutput = False) -> None:
    """View one ticket, including its description, assignment, and notes."""
    with command_errors():
        ticket = TicketDetail.model_validate(TicketService(db).get(ticket_id)).model_dump(mode="json")
    if json_output:
        emit_json(ticket)
    else:
        show_ticket(ticket)


@app.command()
def update(
    ticket_id: TicketId,
    status: Annotated[str | None, typer.Option(help="Set open, pending, or resolved.")] = None,
    priority: Annotated[str | None, typer.Option(help="Set low, medium, high, or urgent.")] = None,
    assign: Annotated[int | None, typer.Option("--assign", min=1, help="Assign to an employee ID.")] = None,
    unassign: Annotated[bool, typer.Option("--unassign", help="Clear the employee assignment.")] = False,
    db: DbPath = DEFAULT_DB_PATH,
    json_output: JsonOutput = False,
) -> None:
    """Update supplied fields; leave all other ticket fields unchanged."""
    if assign is not None and unassign:
        fail("Use either --assign or --unassign, not both.", code=2)
    changes = {}
    if status is not None:
        changes["status"] = status
    if priority is not None:
        changes["priority"] = priority
    if assign is not None or unassign:
        changes["assigned_employee_id"] = None if unassign else assign
    with command_errors():
        ticket = TicketDetail.model_validate(
            TicketService(db).update(ticket_id, TicketUpdate(**changes))
        ).model_dump(mode="json")
    if json_output:
        emit_json(ticket)
    else:
        console.print(f"Ticket #{ticket_id} saved.", style="green")
        show_ticket(ticket)


@app.command()
def note(
    ticket_id: TicketId,
    employee: Annotated[int, typer.Option("--employee", min=1, help="Employee ID authoring the note.")],
    body: Annotated[str, typer.Option("--body", help="Note text, up to 5,000 characters.")],
    public: Annotated[bool, typer.Option("--public", help="Mark as public instead of internal.")] = False,
    db: DbPath = DEFAULT_DB_PATH,
    json_output: JsonOutput = False,
) -> None:
    """Append a note. Notes are internal unless --public is supplied."""
    with command_errors():
        created = NoteRead.model_validate(TicketService(db).add_note(
            ticket_id, NoteCreate(employee_id=employee, body=body, is_internal=not public)
        )).model_dump(mode="json")
    if json_output:
        emit_json(created)
    else:
        console.print(f"Note #{created['id']} added to ticket #{ticket_id}.", style="green")
        show_note(created)


@app.command()
def customers(db: DbPath = DEFAULT_DB_PATH, json_output: JsonOutput = False) -> None:
    """Look up customer IDs, names, companies, and email addresses."""
    with command_errors():
        records = TicketService(db).customers()
    if json_output:
        emit_json(records)
    else:
        show_table("Customers", [("ID", "id"), ("Name", "name"),
                                 ("Company", "company"), ("Email", "email")], records)


@app.command()
def employees(db: DbPath = DEFAULT_DB_PATH, json_output: JsonOutput = False) -> None:
    """Look up employee IDs, names, teams, and email addresses."""
    with command_errors():
        records = TicketService(db).employees()
    if json_output:
        emit_json(records)
    else:
        show_table("Employees", [("ID", "id"), ("Name", "name"),
                                 ("Team", "team"), ("Email", "email")], records)


@app.command()
def tasks(json_output: JsonOutput = False) -> None:
    """List the versioned practice tasks; no database is needed."""
    with command_errors():
        records = [public_task(task) for task in load_catalog().tasks]
    if json_output:
        emit_json(records)
    else:
        show_table("Practice tasks", [("ID", "id"), ("Title", "title"),
                                      ("Difficulty", "difficulty")], records)
        console.print("Use task ID to read instructions. Reset the environment before each attempt.")


@app.command()
def task(
    task_id: Annotated[str, typer.Argument(help="Task ID from the tasks command.")],
    json_output: JsonOutput = False,
) -> None:
    """Read task instructions without exposing internal grading configuration."""
    with command_errors():
        selected = public_task(get_task(task_id))
    if json_output:
        emit_json(selected)
    else:
        console.print(f"{selected['id']}: {selected['title']}", style="bold", markup=False)
        console.print(f"Difficulty: {selected['difficulty']} | Starting dataset: {selected['seed_version']}")
        console.print(selected["instructions"], markup=False)
        console.print(f"Start from a reset environment. When finished, use evaluate {selected['id']}.")


@app.command()
def reset(
    db: DbPath = DEFAULT_DB_PATH,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Confirm restoring the original sample records.")] = False,
    json_output: JsonOutput = False,
) -> None:
    """Discard sample-record edits and restore the original dataset."""
    if not yes:
        if json_output:
            fail("Reset discards sample-record edits. Supply --yes to confirm when using --json.", code=2)
        typer.confirm(
            f"Restore original sample records in {db.resolve()} and discard current edits?",
            default=False, abort=True, err=True,
        )
    with command_errors():
        counts = reset_database(db)
    if json_output:
        emit_json({"reset": True, "database": str(db.resolve()), "counts": counts})
    else:
        console.print("Original sample dataset restored.", style="green")
        console.print(f"Database: {db.resolve()}", markup=False)
        show_counts(counts)


def show_evaluation(report: EvaluationReport) -> None:
    result = "PASS" if report.success else "FAIL"
    console.print(f"{result}: {report.task_title}", style="green" if report.success else "red", markup=False)
    console.print(f"Report: {report.id}")
    console.print(f"Task score: {report.score:g}% ({report.passed_checks}/{report.total_checks} task checks)")
    console.print(f"Evaluated: {report.evaluated_at} | Seed: {report.seed_version}")
    show_table("Task checks", [("Result", "result"), ("Check", "description"),
                               ("Expected", "expected"), ("Actual", "actual")], [
        {"result": "PASS" if check.passed else "FAIL", "description": check.description,
         "expected": json.dumps(check.expected), "actual": json.dumps(check.actual)}
        for check in report.checks
    ])
    show_table("Preservation and integrity", [("Result", "result"), ("Check", "description")], [
        {"result": "PASS" if guard.passed else "FAIL", "description": guard.description}
        for guard in report.guards
    ])
    for check in [*report.checks, *report.guards]:
        if not check.passed:
            for detail in check.details:
                console.print(f"  {detail}", markup=False)


@app.command()
def evaluate(
    task_id: Annotated[str, typer.Argument(help="Task ID to evaluate against the current saved state.")],
    db: DbPath = DEFAULT_DB_PATH,
    json_output: JsonOutput = False,
) -> None:
    """Grade and save a report; exit 3 means the task did not pass."""
    with command_errors():
        result = evaluate_task(task_id, db)
        path = ReportStore(db).save(result)
    if json_output:
        emit_json(result.model_dump(mode="json"))
    else:
        show_evaluation(result)
        console.print(f"Saved report: {path}", markup=False)
    if not result.success:
        raise typer.Exit(code=3)


@app.command()
def reports(
    db: DbPath = DEFAULT_DB_PATH,
    limit: Annotated[int, typer.Option(min=1, max=100, help="Maximum recent reports to show.")] = 20,
    json_output: JsonOutput = False,
) -> None:
    """List recent reports for this environment; history survives reset."""
    with command_errors():
        records = [report_summary(item) for item in ReportStore(db).list(limit)]
    if json_output:
        emit_json(records)
    else:
        show_table("Evaluation history", [("Report ID", "short_id"), ("Task", "task_id"),
                                          ("Result", "result"), ("Score", "score")], [
            dict(record, short_id=record["id"][:8], result="PASS" if record["success"] else "FAIL")
            for record in records
        ])
        console.print("Use report ID (or report for the latest) to view all checks.")


@app.command()
def report(
    report_id: Annotated[str | None, typer.Argument(help="Report ID or unique prefix; defaults to the latest.")] = None,
    db: DbPath = DEFAULT_DB_PATH,
    json_output: JsonOutput = False,
) -> None:
    """Review a saved evaluation without regrading the current database."""
    with command_errors():
        selected = ReportStore(db).get(report_id)
    if json_output:
        emit_json(selected.model_dump(mode="json"))
    else:
        show_evaluation(selected)


def show_action(action: ActionRecord) -> None:
    result = "OK" if action.success else "ERROR"
    console.print(f"Step {action.step}: {action.tool} {json.dumps(action.arguments)} -> {result}", markup=False)
    if action.error:
        console.print(f"  {action.error}", markup=False)


def show_run(record: RunRecord, *, include_actions: bool = True) -> None:
    result = "PASS" if record.success else "FAIL"
    label = "scripted demo" if record.agent == "demo" else f"Ollama ({record.model})"
    console.print(f"Run result: {result} | Agent: {label} | Status: {record.status}",
                  style="green" if record.success else "red", markup=False)
    console.print(f"Run ID: {record.id}")
    console.print(f"Task: {record.task['id']}", markup=False)
    console.print("Agent response (unverified):", style="bold")
    console.print(record.message, markup=False)
    console.print(f"Tool calls recorded: {len(record.actions)}")
    if not record.actions:
        console.print("No tool calls were executed. The response text did not change the task data.",
                      style="yellow", markup=False)
    if include_actions:
        for action in record.actions:
            show_action(action)
    show_evaluation(record.evaluation)
    console.print(f"Run environment: {record.environment_path}", markup=False)


@app.command()
def run(
    task_id: Annotated[str, typer.Argument(help="Task to execute in a fresh isolated dataset.")],
    agent: Annotated[AgentName, typer.Option(help="Scripted demo or a real local Ollama model.")] = AgentName.demo,
    model: Annotated[str | None, typer.Option(help=f"Ollama model tag; defaults to {DEFAULT_OLLAMA_MODEL}.")] = None,
    max_steps: Annotated[int, typer.Option(min=1, max=100, help="Maximum tool calls.")] = 20,
    timeout: Annotated[float, typer.Option(min=1, max=600, help="Ollama run timeout in seconds.")] = 180,
    db: DbPath = DEFAULT_DB_PATH,
    json_output: JsonOutput = False,
) -> None:
    """Run an agent, log its actions, and grade the saved result automatically."""
    if not json_output:
        label = "scripted demo (no AI model)" if agent == AgentName.demo else "local Ollama model"
        console.print(f"Starting {label} in a fresh sample environment...", markup=False)
    with command_errors():
        record = run_task(
            task_id, db, agent=agent.value, model=model, max_steps=max_steps, timeout=timeout,
            on_action=None if json_output else show_action,
        )
    if json_output:
        emit_json(record.model_dump(mode="json"))
    else:
        show_run(record, include_actions=False)
    if not record.success:
        raise typer.Exit(code=3)


@app.command()
def runs(
    db: DbPath = DEFAULT_DB_PATH,
    limit: Annotated[int, typer.Option(min=1, max=100, help="Maximum recent runs.")] = 20,
    json_output: JsonOutput = False,
) -> None:
    """List agent attempts, including the actor type and independent score."""
    with command_errors():
        records = [{"id": item.id, "task_id": item.task["id"], "agent": item.agent,
                    "model": item.model, "status": item.status, "success": item.success,
                    "score": item.evaluation.score, "started_at": item.started_at}
                   for item in RunStore(db).list(limit)]
    if json_output:
        emit_json(records)
    else:
        show_table("Agent runs", [("Run ID", "short_id"), ("Task", "task_id"),
                                  ("Agent", "agent"), ("Result", "result"), ("Score", "score")], [
            dict(item, short_id=item["id"][:8], result="PASS" if item["success"] else "FAIL")
            for item in records
        ])
        console.print("Use trace ID (or trace for the latest) to inspect actions.")


@app.command()
def trace(
    run_id: Annotated[str | None, typer.Argument(help="Run ID or unique prefix; defaults to the latest.")] = None,
    db: DbPath = DEFAULT_DB_PATH,
    json_output: JsonOutput = False,
) -> None:
    """Inspect a saved attempt and its recorded tool calls and grading report."""
    with command_errors():
        record = RunStore(db).get(run_id)
    if json_output:
        emit_json(record.model_dump(mode="json"))
    else:
        show_run(record)
