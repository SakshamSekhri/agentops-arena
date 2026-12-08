"""Verify data integrity, reproducibility, and non-destructive seeding."""

import sqlite3

import pytest
from typer.testing import CliRunner

from workflowbench.__main__ import app
from workflowbench.database import (
    connect_database,
    database_summary,
    initialize_database,
    list_tickets,
)
from workflowbench.seed import build_dataset, seed_database, validate_dataset


def test_seed_is_deterministic_and_has_valid_links(tmp_path):
    assert build_dataset() == build_dataset()
    first_path = tmp_path / "first.db"
    second_path = tmp_path / "second.db"
    created, counts = seed_database(first_path)
    seed_database(second_path)
    assert created
    assert counts == {"customers": 8, "employees": 4, "tickets": 20, "notes": 6}
    assert list_tickets(first_path) == list_tickets(second_path)
    with connect_database(first_path) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        ticket = connection.execute("SELECT * FROM tickets WHERE id = 104").fetchone()
        assert ticket["assigned_employee_id"] is None
        assert ticket["status"] == "open"
        assert ticket["priority"] == "medium"


def test_reseeding_preserves_edits_and_does_not_duplicate_rows(tmp_path):
    path = tmp_path / "support.db"
    _, before = seed_database(path)
    with connect_database(path) as connection:
        connection.execute("UPDATE tickets SET priority = 'urgent' WHERE id = 104")
    created, after = seed_database(path)
    assert not created
    assert after == before
    with connect_database(path) as connection:
        assert connection.execute(
            "SELECT priority FROM tickets WHERE id = 104"
        ).fetchone()[0] == "urgent"


@pytest.mark.parametrize("field,value", [
    ("customer_id", 999),
    ("assigned_employee_id", 999),
    ("status", "unknown"),
    ("priority", "extreme"),
    ("subject", "   "),
])
def test_validation_rejects_invalid_records(field, value):
    dataset = build_dataset()
    dataset["tickets"][0][field] = value
    with pytest.raises(ValueError, match="Invalid seed dataset"):
        validate_dataset(dataset)


def test_invalid_write_rolls_back_the_entire_transaction(tmp_path):
    path = tmp_path / "support.db"
    seed_database(path)
    with pytest.raises(sqlite3.IntegrityError):
        with connect_database(path) as connection:
            connection.execute("UPDATE tickets SET priority = 'urgent' WHERE id = 104")
            connection.execute("UPDATE tickets SET customer_id = 999 WHERE id = 104")
    with connect_database(path) as connection:
        assert connection.execute(
            "SELECT priority FROM tickets WHERE id = 104"
        ).fetchone()[0] == "medium"


def test_seed_refuses_an_unrecognized_nonempty_database(tmp_path):
    path = tmp_path / "existing.db"
    initialize_database(path)
    with connect_database(path) as connection:
        connection.execute(
            "INSERT INTO customers VALUES (99, 'Existing Customer', 'existing@example.com', 'Existing')"
        )
    with pytest.raises(ValueError, match="already contains records"):
        seed_database(path)
    assert database_summary(path)["counts"]["customers"] == 1
    assert database_summary(path)["counts"]["tickets"] == 0


def test_inspection_does_not_create_missing_database(tmp_path):
    path = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        database_summary(path)
    assert not path.exists()


def test_cli_seed_stats_and_ticket_listing(tmp_path):
    runner = CliRunner()
    path = str(tmp_path / "cli.db")
    result = runner.invoke(app, ["seed", "--db", path])
    assert result.exit_code == 0, result.output
    assert "Sample dataset created" in result.output
    repeated = runner.invoke(app, ["seed", "--db", path])
    assert repeated.exit_code == 0, repeated.output
    assert "Already seeded" in repeated.output
    stats = runner.invoke(app, ["stats", "--db", path])
    assert stats.exit_code == 0, stats.output
    assert "open=10" in stats.output
    tickets = runner.invoke(app, ["tickets", "--db", path])
    assert tickets.exit_code == 0, tickets.output
    # Rich wraps cells on narrow terminals; the ticket text must still appear.
    assert "Duplicate" in tickets.output
    assert "payment" in tickets.output
    assert "Unassigned" in tickets.output
