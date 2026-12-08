"""Report persistence, history isolation, CLI grading, and reset behavior."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from workflowbench.cli import app
from workflowbench.environment import reset_database
from workflowbench.grading import evaluate_task
from workflowbench.models import TicketUpdate
from workflowbench.reports import ReportStore
from workflowbench.seed import seed_database
from workflowbench.tickets import TicketService


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "reports.db"
    seed_database(path)
    return path


def test_reports_round_trip_by_id_prefix_and_latest_and_survive_reset(db_path):
    store = ReportStore(db_path)
    failed = evaluate_task("refund-escalation", db_path)
    saved_path = store.save(failed)
    assert saved_path.is_file()
    assert store.get(failed.id) == failed
    assert store.get(failed.id[:8]) == failed
    TicketService(db_path).update(109, TicketUpdate(priority="urgent"))
    passed = evaluate_task("refund-escalation", db_path)
    store.save(passed)
    assert store.get() == passed
    assert len(store.list()) == 2
    reset_database(db_path)
    assert store.get() == passed
    assert len(store.list()) == 2
    assert not evaluate_task("refund-escalation", db_path).success


def test_reports_do_not_overwrite_an_existing_id(db_path):
    store = ReportStore(db_path)
    report = evaluate_task("refund-escalation", db_path)
    store.save(report)
    with pytest.raises(ValueError, match="already exists"):
        store.save(report)
    assert store.get(report.id) == report


def test_failed_publication_leaves_no_partial_report(db_path, monkeypatch):
    store = ReportStore(db_path)
    report = evaluate_task("refund-escalation", db_path)

    def refuse_replace(self, destination):
        raise OSError("Simulated publication failure")

    monkeypatch.setattr(Path, "replace", refuse_replace)
    with pytest.raises(OSError, match="publication failure"):
        store.save(report)
    assert list(store.directory.iterdir()) == []


@pytest.mark.parametrize("identifier", ["../../secret", "not-a-report", "abc"])
def test_report_identifier_cannot_escape_the_history_directory(db_path, identifier):
    with pytest.raises(ValueError, match="hexadecimal"):
        ReportStore(db_path).get(identifier)


def test_ambiguous_prefix_requires_a_longer_id(db_path):
    store = ReportStore(db_path)
    report = evaluate_task("refund-escalation", db_path)
    store.save(report.model_copy(update={"id": "deadbeef" + "0" * 24}))
    store.save(report.model_copy(update={"id": "deadbeef" + "1" * 24}))
    with pytest.raises(ValueError, match="ambiguous"):
        store.get("deadbeef")


def test_history_is_scoped_to_the_full_database_filename(db_path):
    store = ReportStore(db_path)
    alternate = ReportStore(db_path.with_suffix(".sqlite3"))
    assert store.directory != alternate.directory
    store.save(evaluate_task("refund-escalation", db_path))
    assert alternate.list() == []
    assert not alternate.directory.exists()


def test_cli_evaluation_failure_success_and_saved_history(db_path):
    runner = CliRunner()

    def invoke(*args, expected=0):
        result = runner.invoke(app, [*args, "--db", str(db_path)])
        assert result.exit_code == expected, result.output
        return result

    initial = json.loads(invoke("evaluate", "refund-escalation", "--json", expected=3).stdout)
    assert initial["score"] == 0
    assert initial["success"] is False
    invoke("update", "109", "--priority", "urgent")
    passing = json.loads(invoke("evaluate", "refund-escalation", "--json").stdout)
    assert passing["score"] == 100
    assert passing["success"] is True
    assert json.loads(invoke("report", "--json").stdout) == passing
    assert json.loads(invoke("report", initial["id"][:8], "--json").stdout) == initial
    history = json.loads(invoke("reports", "--json").stdout)
    assert len(history) == 2
    assert history[0]["id"] == passing["id"]
    assert history[1]["id"] == initial["id"]
    invoke("reset", "--yes")
    assert json.loads(invoke("report", "--json").stdout) == passing
    assert len(json.loads(invoke("reports", "--json").stdout)) == 2


def test_human_report_explains_failure_and_empty_history_is_clean(db_path):
    runner = CliRunner()
    empty = runner.invoke(app, ["reports", "--db", str(db_path), "--json"])
    assert json.loads(empty.stdout) == []
    missing = runner.invoke(app, ["report", "--db", str(db_path), "--json"])
    assert missing.exit_code == 1
    assert missing.stdout == ""
    assert "No evaluation reports" in missing.stderr
    result = runner.invoke(app, ["evaluate", "duplicate-payment-workflow", "--db", str(db_path)])
    assert result.exit_code == 3
    assert "FAIL" in result.stdout
    assert "0/4 task checks" in result.stdout
    assert "Found 0 exact matching new notes" in result.stdout
    assert "Saved report:" in result.stdout


def test_unknown_task_does_not_create_report_directory(db_path):
    result = CliRunner().invoke(app, ["evaluate", "unknown-task", "--db", str(db_path), "--json"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert not ReportStore(db_path).directory.exists()
