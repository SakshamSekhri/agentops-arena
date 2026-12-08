"""Independent success, partial, and adverse scenarios for final-state grading."""

import hashlib
import sqlite3

import pytest

from workflowbench.database import connect_database
from workflowbench.grading import evaluate_task
from workflowbench.models import NoteCreate, TicketUpdate
from workflowbench.seed import seed_database
from workflowbench.tickets import TicketService


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "grading.db"
    seed_database(path)
    return path


def solve_duplicate_payment(path):
    service = TicketService(path)
    service.update(104, TicketUpdate(priority="high", status="pending", assigned_employee_id=1))
    service.add_note(104, NoteCreate(employee_id=1, body="Invoice review requested."))


def failed_guards(report):
    return {guard.id for guard in report.guards if not guard.passed}


@pytest.mark.parametrize("task_id", [
    "refund-escalation", "order-assignment", "upload-resolution",
    "billing-triage", "duplicate-payment-workflow",
])
def test_untouched_tasks_score_zero_without_reward_for_preservation(db_path, task_id):
    report = evaluate_task(task_id, db_path)
    assert not report.success
    assert report.score == 0
    assert report.passed_checks == 0
    assert all(guard.passed for guard in report.guards)


@pytest.mark.parametrize("task_id", [
    "refund-escalation", "order-assignment", "upload-resolution",
    "billing-triage", "duplicate-payment-workflow",
])
def test_complete_workflows_pass(db_path, task_id):
    service = TicketService(db_path)
    if task_id == "refund-escalation":
        service.update(109, TicketUpdate(priority="urgent"))
    elif task_id == "order-assignment":
        service.update(111, TicketUpdate(assigned_employee_id=3))
    elif task_id == "upload-resolution":
        service.update(119, TicketUpdate(status="resolved"))
        service.add_note(119, NoteCreate(employee_id=2, body="Upload issue resolved."))
    elif task_id == "billing-triage":
        service.update(104, TicketUpdate(priority="urgent"))
        service.update(109, TicketUpdate(priority="urgent"))
    else:
        solve_duplicate_payment(db_path)
    report = evaluate_task(task_id, db_path)
    assert report.success
    assert report.score == 100
    assert report.passed_checks == report.total_checks
    assert failed_guards(report) == set()


def test_partial_workflow_explains_missing_steps(db_path):
    TicketService(db_path).update(104, TicketUpdate(priority="high"))
    report = evaluate_task("duplicate-payment-workflow", db_path)
    assert report.score == 25
    assert report.passed_checks == 1
    assert report.total_checks == 4
    assert not report.success
    missing_note = next(check for check in report.checks if check.id.startswith("note."))
    assert not missing_note.passed
    assert missing_note.actual == []
    assert "Found 0" in missing_note.details[0]


def test_full_goal_score_does_not_override_unrelated_edits(db_path):
    solve_duplicate_payment(db_path)
    TicketService(db_path).update(107, TicketUpdate(priority="urgent"))
    report = evaluate_task("duplicate-payment-workflow", db_path)
    assert report.score == 100
    assert not report.success
    assert failed_guards(report) == {"tickets_preserved"}
    guard = next(guard for guard in report.guards if guard.id == "tickets_preserved")
    assert any("107" in detail and "priority" in detail for detail in guard.details)


@pytest.mark.parametrize("statement,guard_id", [
    ("UPDATE customers SET company = 'Changed company' WHERE id = 1", "customers_preserved"),
    ("UPDATE employees SET name = 'Different employee' WHERE id = 1", "employees_preserved"),
    ("UPDATE tickets SET subject = 'Changed subject' WHERE id = 104", "tickets_preserved"),
    ("UPDATE notes SET body = 'Changed existing note' WHERE id = 1", "notes_preserved"),
    ("DELETE FROM notes WHERE id = 1", "notes_preserved"),
])
def test_preservation_includes_existing_fields_and_notes(db_path, statement, guard_id):
    solve_duplicate_payment(db_path)
    with connect_database(db_path) as connection:
        connection.execute(statement)
    report = evaluate_task("duplicate-payment-workflow", db_path)
    assert not report.success
    assert guard_id in failed_guards(report)


@pytest.mark.parametrize("note", [
    NoteCreate(employee_id=1, body="Wrong note text."),
    NoteCreate(employee_id=2, body="Invoice review requested."),
    NoteCreate(employee_id=1, body="Invoice review requested.", is_internal=False),
])
def test_note_text_author_and_visibility_must_all_match(db_path, note):
    service = TicketService(db_path)
    service.update(104, TicketUpdate(priority="high", status="pending", assigned_employee_id=1))
    service.add_note(104, note)
    report = evaluate_task("duplicate-payment-workflow", db_path)
    assert report.score == 75
    assert not report.success
    assert "no_unexpected_notes" in failed_guards(report)


def test_duplicate_required_notes_are_rejected(db_path):
    solve_duplicate_payment(db_path)
    TicketService(db_path).add_note(104, NoteCreate(employee_id=1, body="Invoice review requested."))
    report = evaluate_task("duplicate-payment-workflow", db_path)
    assert not report.success
    assert report.score == 75
    assert "no_unexpected_notes" in failed_guards(report)
    assert any("Found 2" in detail for check in report.checks for detail in check.details)


def test_additional_records_and_notes_are_detected(db_path):
    solve_duplicate_payment(db_path)
    TicketService(db_path).add_note(105, NoteCreate(employee_id=2, body="Unrequested extra note."))
    with connect_database(db_path) as connection:
        connection.execute("INSERT INTO customers VALUES (99, 'Extra', 'extra@example.com', 'Extra')")
    report = evaluate_task("duplicate-payment-workflow", db_path)
    assert report.score == 100
    assert not report.success
    assert {"customers_preserved", "no_unexpected_notes"} <= failed_guards(report)


def test_deleted_target_is_a_failure_instead_of_a_crash(db_path):
    with connect_database(db_path) as connection:
        connection.execute("DELETE FROM tickets WHERE id = 109")
    report = evaluate_task("refund-escalation", db_path)
    assert not report.success
    assert report.score == 0
    assert "tickets_preserved" in failed_guards(report)
    assert report.checks[0].details == ["Target ticket is missing."]


def test_foreign_key_corruption_is_detected(db_path):
    connection = sqlite3.connect(db_path)
    with connection:
        connection.execute("UPDATE tickets SET customer_id = 999 WHERE id = 104")
    connection.close()
    report = evaluate_task("duplicate-payment-workflow", db_path)
    assert not report.success
    assert "database_integrity" in failed_guards(report)


def test_grading_is_read_only_and_fingerprints_are_stable(db_path):
    solve_duplicate_payment(db_path)
    before = hashlib.sha256(db_path.read_bytes()).hexdigest()
    first = evaluate_task("duplicate-payment-workflow", db_path)
    second = evaluate_task("duplicate-payment-workflow", db_path)
    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
    assert first.id != second.id
    assert first.state_fingerprint == second.state_fingerprint
    assert first.task_fingerprint == second.task_fingerprint


def test_incompatible_environment_is_refused_without_changes(db_path, tmp_path):
    with connect_database(db_path) as connection:
        connection.execute("UPDATE metadata SET value = 'unknown-version' WHERE key = 'seed_version'")
    with pytest.raises(ValueError, match="current WorkflowBench seed"):
        evaluate_task("refund-escalation", db_path)
    missing = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        evaluate_task("refund-escalation", missing)
    assert not missing.exists()
