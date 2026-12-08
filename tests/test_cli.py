"""Test terminal workflows, machine-readable output, and failure behavior."""

import json

import pytest
from typer.testing import CliRunner

from workflowbench.cli import app
from workflowbench.database import connect_database
from workflowbench.seed import seed_database


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "cli.db"
    seed_database(path)
    return path


@pytest.fixture
def invoke(db_path):
    runner = CliRunner()

    def run(*arguments, expected=0):
        result = runner.invoke(app, [*arguments, "--db", str(db_path)])
        assert result.exit_code == expected, result.output
        return result

    return run


def test_json_directory_seed_and_stats_outputs(invoke):
    customers = json.loads(invoke("customers", "--json").stdout)
    employees = json.loads(invoke("employees", "--json").stdout)
    assert len(customers) == 8
    assert customers[0]["name"] == "Rahul Mehta"
    assert len(employees) == 4
    assert employees[0]["name"] == "Priya Singh"
    stats = json.loads(invoke("stats", "--json").stdout)
    assert stats["counts"]["tickets"] == 20
    seeded = json.loads(invoke("seed", "--json").stdout)
    assert seeded["created"] is False
    assert seeded["counts"] == stats["counts"]


@pytest.mark.parametrize("arguments,expected_ids,total", [
    (["--query", "Rahul", "--status", "open"], [104, 109], 2),
    (["-q", "Acme", "--customer", "1", "--unassigned"], [104, 109], 2),
    (["--employee", "1"], [103, 113, 118], 3),
    (["--category", "technical", "--priority", "urgent"], [105, 114], 2),
    (["--limit", "2", "--offset", "1"], [102, 103], 20),
])
def test_search_options_map_to_shared_filters(invoke, arguments, expected_ids, total):
    page = json.loads(invoke("tickets", *arguments, "--json").stdout)
    assert [ticket["id"] for ticket in page["items"]] == expected_ids
    assert page["total"] == total


def test_complete_cli_workflow_persists_changes_and_preserves_other_tickets(invoke, db_path):
    with connect_database(db_path) as connection:
        other_tickets_before = [tuple(row) for row in connection.execute(
            "SELECT * FROM tickets WHERE id != 104 ORDER BY id"
        )]
    updated = json.loads(invoke(
        "update", "104", "--priority", "high", "--status", "pending", "--assign", "1", "--json"
    ).stdout)
    assert updated["assigned_employee_name"] == "Priya Singh"
    assert updated["priority"] == "high"
    assert updated["status"] == "pending"
    note = json.loads(invoke(
        "note", "104", "--employee", "1", "--body", "Invoice review requested.", "--json"
    ).stdout)
    assert note["is_internal"] is True
    saved = json.loads(invoke("show", "104", "--json").stdout)
    assert saved["notes"] == [note]
    with connect_database(db_path) as connection:
        row = connection.execute(
            "SELECT priority, status, assigned_employee_id FROM tickets WHERE id = 104"
        ).fetchone()
        assert tuple(row) == ("high", "pending", 1)
        other_tickets_after = [tuple(row) for row in connection.execute(
            "SELECT * FROM tickets WHERE id != 104 ORDER BY id"
        )]
    assert other_tickets_after == other_tickets_before


def test_unassign_is_explicit_and_partial_updates_preserve_other_fields(invoke):
    before = json.loads(invoke("show", "101", "--json").stdout)
    changed = json.loads(invoke("update", "101", "--priority", "urgent", "--json").stdout)
    assert changed["assigned_employee_id"] == before["assigned_employee_id"]
    assert changed["status"] == before["status"]
    unassigned = json.loads(invoke("update", "101", "--unassign", "--json").stdout)
    assert unassigned["assigned_employee_id"] is None
    assert unassigned["priority"] == "urgent"


def test_public_note_flag_and_literal_human_output(invoke):
    result = invoke("note", "104", "--employee", "1", "--body", "Invoice [red]review[/red].", "--public")
    assert "(public)" in result.stdout
    assert "Invoice [red]review[/red]." in result.stdout
    note = json.loads(invoke("show", "104", "--json").stdout)["notes"][0]
    assert note["is_internal"] is False
    assert note["body"] == "Invoice [red]review[/red]."


@pytest.mark.parametrize("arguments", [
    ["update", "104"],
    ["update", "104", "--assign", "1", "--unassign"],
    ["update", "104", "--status", "closed"],
    ["update", "104", "--priority", "high", "--assign", "999"],
    ["update", "104", "--assign", "0"],
    ["note", "104", "--employee", "1", "--body", "   "],
    ["note", "104", "--employee", "999", "--body", "A note"],
    ["tickets", "--employee", "1", "--unassigned"],
    ["tickets", "--limit", "101"],
    ["tickets", "--priority", "extreme"],
])
def test_invalid_commands_write_only_stderr_and_preserve_data(invoke, arguments):
    before = json.loads(invoke("show", "104", "--json").stdout)
    result = invoke(*arguments, "--json", expected=2)
    assert result.stdout == ""
    assert result.stderr
    assert "Traceback" not in result.stderr
    assert json.loads(invoke("show", "104", "--json").stdout) == before


def test_missing_ticket_has_clean_error(invoke):
    result = invoke("show", "999", "--json", expected=1)
    assert result.stdout == ""
    assert "Ticket 999 was not found" in result.stderr


def test_missing_database_is_not_created(tmp_path):
    path = tmp_path / "missing.db"
    result = CliRunner().invoke(app, ["show", "104", "--db", str(path), "--json"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "Run seed first" in result.stderr
    assert not path.exists()


def test_human_ticket_details_and_empty_search(invoke):
    shown = invoke("show", "104")
    assert "Rahul Mehta" in shown.stdout
    assert "Duplicate payment" in shown.stdout
    assert "Assigned to: Unassigned" in shown.stdout
    assert "Notes: 0" in shown.stdout
    empty = invoke("tickets", "--query", "nonexistent-customer")
    assert "Showing 0 of 0 matching tickets" in empty.stdout


def test_cli_and_api_observe_the_same_updates(invoke, db_path):
    from fastapi.testclient import TestClient
    from workflowbench.api import create_app

    cli_result = json.loads(invoke("update", "104", "--priority", "high", "--json").stdout)
    with TestClient(create_app(db_path)) as client:
        assert client.get("/tickets/104").json() == cli_result
        assert client.patch("/tickets/104", json={"status": "pending"}).status_code == 200
    assert json.loads(invoke("show", "104", "--json").stdout)["status"] == "pending"
