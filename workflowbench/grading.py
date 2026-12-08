"""Grade final database state against a task and the versioned seed."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from workflowbench.database import DATA_TABLES, DEFAULT_DB_PATH, connect_database
from workflowbench.seed import Dataset, SEED_VERSION, build_dataset
from workflowbench.tasks import TaskDefinition, get_task
from workflowbench.tickets import utc_timestamp


class CheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    passed: bool
    expected: Any = None
    actual: Any = None
    details: list[str] = Field(default_factory=list)


class EvaluationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_version: Literal[1] = 1
    grader_version: Literal["1.0"] = "1.0"
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    task_id: str
    task_title: str
    evaluated_at: str
    source_database: str
    seed_version: str
    task_fingerprint: str
    state_fingerprint: str
    score: float = Field(ge=0, le=100)
    passed_checks: int = Field(ge=0)
    total_checks: int = Field(gt=0)
    success: bool
    checks: list[CheckResult]
    guards: list[CheckResult]


def fingerprint(value: Any) -> str:
    content = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def read_state(
    db_path: Path, expected_seed_version: str = SEED_VERSION
) -> tuple[dict[str, list[dict]], list[str]]:
    """Read all records and integrity results from one consistent snapshot."""
    with connect_database(db_path) as connection:
        connection.execute("BEGIN")
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ) if not row[0].startswith("sqlite_")}
        if tables != {"metadata", *DATA_TABLES}:
            raise ValueError("Evaluation requires a recognized WorkflowBench sample database.")
        marker = connection.execute(
            "SELECT value FROM metadata WHERE key = 'seed_version'"
        ).fetchone()
        if marker is None or marker[0] != expected_seed_version:
            raise ValueError("Evaluation requires the current WorkflowBench seed version.")
        state = {
            table: [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY 1")]
            for table in DATA_TABLES
        }
        state["metadata"] = [dict(row) for row in connection.execute("SELECT * FROM metadata ORDER BY key")]
        problems = [f"Foreign-key violation: {tuple(row)}" for row in
                    connection.execute("PRAGMA foreign_key_check")]
        problems.extend(f"SQLite integrity: {row[0]}" for row in
                        connection.execute("PRAGMA integrity_check") if row[0] != "ok")
    return state, problems


def preservation_check(
    table: str, baseline: list[dict], actual: list[dict],
    allowed_fields: dict[int, set[str]] | None = None,
    allow_new_rows: bool = False,
) -> CheckResult:
    expected_rows = {row["id"]: row for row in baseline}
    actual_rows = {row["id"]: row for row in actual}
    differences = []
    for record_id in sorted(expected_rows.keys() - actual_rows.keys()):
        differences.append(f"{table} #{record_id} was deleted.")
    if not allow_new_rows:
        for record_id in sorted(actual_rows.keys() - expected_rows.keys()):
            differences.append(f"Unexpected {table} record #{record_id} was added.")
    for record_id in sorted(expected_rows.keys() & actual_rows.keys()):
        allowed = (allowed_fields or {}).get(record_id, set())
        for field, expected in expected_rows[record_id].items():
            observed = actual_rows[record_id].get(field)
            if field not in allowed and observed != expected:
                differences.append(
                    f"{table} #{record_id} {field}: expected {expected!r}, found {observed!r}."
                )
    return CheckResult(
        id=f"{table}_preserved",
        description=f"Preserve existing {table} and all changes outside the task scope",
        passed=not differences, details=differences,
    )


def note_signature(note: dict) -> tuple:
    return (note["ticket_id"], note["employee_id"], note["body"], bool(note["is_internal"]))


def evaluate_task(
    task_id: str,
    db_path: Path = DEFAULT_DB_PATH,
    *,
    task: TaskDefinition | None = None,
    baseline: Dataset | None = None,
    seed_version: str = SEED_VERSION,
) -> EvaluationReport:
    """Inspect without modifying the environment; every check is mandatory."""
    task = task or get_task(task_id)
    baseline = build_dataset() if baseline is None else baseline
    actual, integrity_problems = read_state(db_path, expected_seed_version=seed_version)
    tickets = {ticket["id"]: ticket for ticket in actual["tickets"]}
    checks = []
    allowed_fields = {}
    for expected in task.expected_tickets:
        changes = expected.changes.model_dump(exclude_unset=True)
        allowed_fields[expected.ticket_id] = {*changes, "updated_at"}
        current = tickets.get(expected.ticket_id)
        for field, value in changes.items():
            observed = current[field] if current is not None else None
            checks.append(CheckResult(
                id=f"ticket.{expected.ticket_id}.{field}",
                description=f"Ticket #{expected.ticket_id}: {field}",
                passed=current is not None and observed == value,
                expected=value, actual=observed,
                details=[] if current is not None else ["Target ticket is missing."],
            ))

    seed_note_ids = {note["id"] for note in baseline["notes"]}
    added_notes = [note for note in actual["notes"] if note["id"] not in seed_note_ids]
    expected_note_counts = Counter()
    for index, required in enumerate(task.required_notes, start=1):
        specification = {"ticket_id": required.ticket_id, **required.note.model_dump()}
        signature = note_signature(specification)
        expected_note_counts[signature] += 1
        matches = [note for note in added_notes if note_signature(note) == signature]
        notes_on_target = [note for note in added_notes if note["ticket_id"] == required.ticket_id]
        checks.append(CheckResult(
            id=f"note.{required.ticket_id}.{index}",
            description=f"Exactly one new note on ticket #{required.ticket_id} with the required author, text, and visibility",
            passed=len(matches) == 1, expected=specification,
            actual=[{"id": note["id"], "employee_id": note["employee_id"],
                     "body": note["body"], "is_internal": bool(note["is_internal"])}
                    for note in notes_on_target],
            details=[f"Found {len(matches)} exact matching new notes; expected 1."],
        ))

    remaining_notes = expected_note_counts.copy()
    unexpected_notes = []
    for note in added_notes:
        signature = note_signature(note)
        if remaining_notes[signature] > 0:
            remaining_notes[signature] -= 1
        else:
            unexpected_notes.append(
                f"Unexpected or duplicate note #{note['id']} on ticket #{note['ticket_id']}: "
                f"employee {note['employee_id']}, internal={bool(note['is_internal'])}, body={note['body']!r}."
            )

    guards = [
        preservation_check("customers", baseline["customers"], actual["customers"]),
        preservation_check("employees", baseline["employees"], actual["employees"]),
        preservation_check("tickets", baseline["tickets"], actual["tickets"], allowed_fields),
        preservation_check("notes", baseline["notes"], actual["notes"], allow_new_rows=True),
        CheckResult(id="no_unexpected_notes", description="Do not add extra, incorrect, or duplicate notes",
                    passed=not unexpected_notes, details=unexpected_notes),
        CheckResult(id="database_integrity", description="Maintain SQLite and foreign-key integrity",
                    passed=not integrity_problems, details=integrity_problems),
    ]
    passed_checks = sum(check.passed for check in checks)
    return EvaluationReport(
        id=uuid4().hex, task_id=task.id, task_title=task.title,
        evaluated_at=utc_timestamp(), source_database=str(Path(db_path).resolve()),
        seed_version=seed_version,
        task_fingerprint=fingerprint(task.model_dump(mode="json")),
        state_fingerprint=fingerprint(actual),
        score=round(100 * passed_checks / len(checks), 2),
        passed_checks=passed_checks, total_checks=len(checks),
        success=all(check.passed for check in checks) and all(guard.passed for guard in guards),
        checks=checks, guards=guards,
    )
