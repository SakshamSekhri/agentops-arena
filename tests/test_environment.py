"""Verify reset restores complete records atomically and respects confirmation."""

import json
import sqlite3

import pytest
from typer.testing import CliRunner

import workflowbench.environment as environment
from workflowbench.cli import app
from workflowbench.database import DATA_TABLES, connect_database
from workflowbench.environment import reset_database
from workflowbench.models import NoteCreate, TicketUpdate
from workflowbench.seed import seed_database
from workflowbench.tickets import TicketService


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "sample environment #1.db"
    seed_database(path)
    return path


def snapshot(path):
    with connect_database(path) as connection:
        return {
            table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY 1")]
            for table in ("metadata", *DATA_TABLES)
        }


def edit_environment(path):
    service = TicketService(path)
    service.update(104, TicketUpdate(priority="urgent", status="pending", assigned_employee_id=1))
    service.add_note(104, NoteCreate(employee_id=1, body="A temporary attempt."))
    with connect_database(path) as connection:
        connection.execute("UPDATE customers SET name = 'Edited customer' WHERE id = 1")
        connection.execute("INSERT INTO customers VALUES (99, 'Extra customer', 'extra@example.com', 'Extra')")


def test_reset_restores_the_entire_baseline_and_is_repeatable(db_path):
    baseline = snapshot(db_path)
    edit_environment(db_path)
    assert snapshot(db_path) != baseline
    counts = reset_database(db_path)
    assert counts == {"customers": 8, "employees": 4, "tickets": 20, "notes": 6}
    assert snapshot(db_path) == baseline
    reset_database(db_path)
    assert snapshot(db_path) == baseline
    with connect_database(db_path) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_reset_rolls_back_deleted_and_inserted_records_on_failure(db_path, monkeypatch):
    edit_environment(db_path)
    before = snapshot(db_path)

    def fail_midway(connection, dataset):
        connection.execute("INSERT INTO customers VALUES (1, 'Partial', 'partial@example.com', 'Partial')")
        raise sqlite3.IntegrityError("Simulated insertion failure")

    monkeypatch.setattr(environment, "insert_dataset", fail_midway)
    with pytest.raises(sqlite3.IntegrityError, match="Simulated insertion failure"):
        reset_database(db_path)
    assert snapshot(db_path) == before


@pytest.mark.parametrize("case", ["marker", "extra_table"])
def test_reset_refuses_unrecognized_versions_or_extra_tables(db_path, case):
    with connect_database(db_path) as connection:
        if case == "marker":
            connection.execute("UPDATE metadata SET value = 'unknown' WHERE key = 'seed_version'")
        else:
            connection.execute("CREATE TABLE external_records (value TEXT)")
            connection.execute("INSERT INTO external_records VALUES ('Keep me')")
    before = snapshot(db_path)
    with pytest.raises(ValueError, match="Reset requires"):
        reset_database(db_path)
    assert snapshot(db_path) == before
    if case == "extra_table":
        with connect_database(db_path) as connection:
            assert connection.execute("SELECT value FROM external_records").fetchone()[0] == "Keep me"


def test_reset_does_not_create_a_missing_database(tmp_path):
    missing = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        reset_database(missing)
    assert not missing.exists()


def test_reset_does_not_modify_an_unrelated_database(tmp_path):
    path = tmp_path / "unrelated.db"
    connection = sqlite3.connect(path)
    with connection:
        connection.execute("CREATE TABLE personal_records (body TEXT)")
        connection.execute("INSERT INTO personal_records VALUES ('Keep this record')")
    connection.close()
    with pytest.raises(ValueError, match="recognized WorkflowBench"):
        reset_database(path)
    connection = sqlite3.connect(path)
    try:
        assert connection.execute("SELECT body FROM personal_records").fetchone()[0] == "Keep this record"
    finally:
        connection.close()


def test_cancelled_reset_keeps_existing_edits(db_path):
    edit_environment(db_path)
    before = snapshot(db_path)
    result = CliRunner().invoke(app, ["reset", "--db", str(db_path)], input="n\n")
    assert result.exit_code == 1
    assert snapshot(db_path) == before


def test_confirmed_reset_restores_records(db_path):
    baseline = snapshot(db_path)
    edit_environment(db_path)
    result = CliRunner().invoke(app, ["reset", "--db", str(db_path)], input="y\n")
    assert result.exit_code == 0, result.output
    assert "restored" in result.stdout
    assert snapshot(db_path) == baseline


def test_json_reset_requires_explicit_yes(db_path):
    edit_environment(db_path)
    before = snapshot(db_path)
    runner = CliRunner()
    refused = runner.invoke(app, ["reset", "--db", str(db_path), "--json"])
    assert refused.exit_code == 2
    assert refused.stdout == ""
    assert "--yes" in refused.stderr
    assert snapshot(db_path) == before
    confirmed = runner.invoke(app, ["reset", "--db", str(db_path), "--yes", "--json"])
    assert confirmed.exit_code == 0, confirmed.output
    assert json.loads(confirmed.stdout)["counts"]["notes"] == 6
    assert TicketService(db_path).get(104)["notes"] == []


def test_reset_only_changes_the_selected_database(db_path, tmp_path):
    other = tmp_path / "other.db"
    seed_database(other)
    edit_environment(db_path)
    edit_environment(other)
    other_before = snapshot(other)
    reset_database(db_path)
    assert snapshot(other) == other_before
    assert TicketService(db_path).get(104)["priority"] == "medium"
