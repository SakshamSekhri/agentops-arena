"""Validate the catalog, starting scenarios, and agent-facing instructions."""

import json

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from workflowbench.cli import app
from workflowbench.seed import SEED_VERSION, build_dataset
from workflowbench.tasks import CATALOG_PATH, TaskCatalog, get_task, load_catalog, public_task


def test_five_tasks_match_the_seed_and_round_trip():
    catalog = load_catalog()
    assert catalog.seed_version == SEED_VERSION
    assert len(catalog.tasks) == 5
    assert {task.id for task in catalog.tasks} == {
        "refund-escalation", "order-assignment", "upload-resolution",
        "billing-triage", "duplicate-payment-workflow",
    }
    restored = TaskCatalog.model_validate_json(catalog.model_dump_json())
    assert restored == catalog
    assert get_task("duplicate-payment-workflow").required_notes[0].note.body == "Invoice review requested."


def test_bulk_task_targets_every_matching_seed_ticket():
    expected_ids = {expected.ticket_id for expected in get_task("billing-triage").expected_tickets}
    matches = {ticket["id"] for ticket in build_dataset()["tickets"]
               if ticket["category"] == "billing" and ticket["status"] == "open"
               and ticket["assigned_employee_id"] is None}
    assert expected_ids == matches == {104, 109}


def test_public_tasks_include_instructions_without_grader_answers():
    for task in load_catalog().tasks:
        result = public_task(task)
        assert result["instructions"]
        assert result["seed_version"] == SEED_VERSION
        assert result["preserve_other_records"] is True
        assert "expected_tickets" not in result
        assert "required_notes" not in result


@pytest.mark.parametrize("case", ["duplicate_id", "unknown_ticket", "unknown_employee", "seed_version", "already_complete"])
def test_catalog_rejects_invalid_or_stale_scenarios(case):
    raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if case == "duplicate_id":
        raw["tasks"][1]["id"] = raw["tasks"][0]["id"]
    elif case == "unknown_ticket":
        raw["tasks"][0]["expected_tickets"][0]["ticket_id"] = 999
    elif case == "unknown_employee":
        raw["tasks"][1]["expected_tickets"][0]["changes"]["assigned_employee_id"] = 999
    elif case == "seed_version":
        raw["seed_version"] = "unknown-version"
    else:
        raw["tasks"][0]["expected_tickets"][0]["changes"]["priority"] = "high"
    with pytest.raises(ValidationError):
        TaskCatalog.model_validate(raw)


def test_task_commands_need_no_database_and_hide_expected_values(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    listing = runner.invoke(app, ["tasks", "--json"])
    assert listing.exit_code == 0, listing.output
    assert len(json.loads(listing.stdout)) == 5
    selected = runner.invoke(app, ["task", "refund-escalation", "--json"])
    assert selected.exit_code == 0, selected.output
    result = json.loads(selected.stdout)
    assert result["id"] == "refund-escalation"
    assert "expected_tickets" not in result
    human = runner.invoke(app, ["task", "refund-escalation"])
    assert human.exit_code == 0, human.output
    assert "Rahul Mehta" in human.stdout
    assert list(tmp_path.iterdir()) == []


def test_unknown_task_has_clean_error():
    result = CliRunner().invoke(app, ["task", "missing-task", "--json"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "was not found" in result.stderr
    assert "Traceback" not in result.stderr
