"""Agent tool boundaries, isolated execution, traces, and independent grading."""

import asyncio
import hashlib
import json

import pytest
from typer.testing import CliRunner

from workflowbench.agent_tools import StepLimit, ToolExecutor
from workflowbench.cli import app
from workflowbench.grading import evaluate_task
from workflowbench.models import TicketUpdate
from workflowbench.reports import ReportStore
from workflowbench.runner import RunStore, run_task
from workflowbench.seed import seed_database
from workflowbench.tasks import get_task
from workflowbench.tickets import TicketService


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "manual.db"
    seed_database(path)
    return path


@pytest.mark.parametrize("task_id", [
    "refund-escalation", "order-assignment", "upload-resolution",
    "billing-triage", "duplicate-payment-workflow",
])
def test_demo_completes_all_tasks_without_modifying_manual_work(db_path, task_id):
    TicketService(db_path).update(101, TicketUpdate(priority="urgent"))
    before = hashlib.sha256(db_path.read_bytes()).hexdigest()
    record = run_task(task_id, db_path)
    assert record.success
    assert record.agent == "demo"
    assert record.model is None
    assert record.evaluation.score == 100
    assert all(action.success for action in record.actions)
    assert [action.step for action in record.actions] == list(range(1, len(record.actions) + 1))
    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
    assert "expected_tickets" not in record.task
    assert "required_notes" not in record.task
    assert RunStore(db_path).get(record.id[:8]) == record
    assert ReportStore(db_path).get().id == record.evaluation.id


def test_repeated_attempts_start_fresh_and_keep_separate_notes(db_path):
    first = run_task("duplicate-payment-workflow", db_path)
    second = run_task("duplicate-payment-workflow", db_path)
    assert first.success and second.success
    assert first.environment_path != second.environment_path
    assert len(RunStore(db_path).list()) == 2
    from pathlib import Path
    assert len(TicketService(Path(first.environment_path)).get(104)["notes"]) == 1
    assert len(TicketService(Path(second.environment_path)).get(104)["notes"]) == 1
    assert TicketService(db_path).get(104)["notes"] == []


def test_tool_budget_stops_execution_and_saves_the_failed_attempt(db_path):
    record = run_task("duplicate-payment-workflow", db_path, max_steps=1)
    assert record.status == "limit_reached"
    assert not record.success
    assert len(record.actions) == 1
    assert record.evaluation.score == 0
    assert RunStore(db_path).get().status == "limit_reached"


def test_invalid_and_unavailable_tools_cannot_modify_data(db_path):
    tools = ToolExecutor(TicketService(db_path))
    before = TicketService(db_path).get(104)
    assert not tools.call("reset", {})["ok"]
    assert not tools.call("execute_sql", {"sql": "DELETE FROM tickets"})["ok"]
    assert not tools.call("update_ticket", {
        "ticket_id": 104, "priority": "high", "assigned_employee_id": 999,
    })["ok"]
    assert not tools.call("update_ticket", {"ticket_id": 104})["ok"]
    assert not tools.call("add_note", {"ticket_id": 104, "employee_id": 1, "body": "  "})["ok"]
    assert TicketService(db_path).get(104) == before
    assert len(tools.actions) == 5
    assert all(not action.success for action in tools.actions)


def test_missing_ticket_guidance_uses_discovery_without_revealing_an_answer(db_path):
    tools = ToolExecutor(TicketService(db_path))
    response = tools.call("get_ticket", {"ticket_id": 12345})
    assert response["ok"] is False
    assert "search_tickets" in response["error"]
    assert "Do not guess" in response["error"]
    assert "109" not in response["error"]
    assert tools.actions[0].error == response["error"]


def test_cli_run_trace_and_history_are_machine_readable(db_path):
    runner = CliRunner()
    result = runner.invoke(app, ["run", "refund-escalation", "--agent", "demo", "--db", str(db_path), "--json"])
    assert result.exit_code == 0, result.output
    record = json.loads(result.stdout)
    assert record["success"]
    assert record["agent"] == "demo"
    trace = runner.invoke(app, ["trace", record["id"][:8], "--db", str(db_path), "--json"])
    assert json.loads(trace.stdout) == record
    history = runner.invoke(app, ["runs", "--db", str(db_path), "--json"])
    assert json.loads(history.stdout)[0]["id"] == record["id"]
    graded = runner.invoke(app, ["report", "--db", str(db_path), "--json"])
    assert json.loads(graded.stdout)["id"] == record["evaluation"]["id"]


def test_human_run_labels_scripted_demo_and_streams_actions(db_path):
    result = CliRunner().invoke(app, ["run", "refund-escalation", "--db", str(db_path)])
    assert result.exit_code == 0, result.output
    assert "scripted demo (no AI model)" in result.stdout
    assert "Step 1: search_tickets" in result.stdout
    assert "Run result: PASS" in result.stdout


def test_invalid_run_options_do_not_create_artifacts(db_path):
    with pytest.raises(ValueError, match="Agent must"):
        run_task("refund-escalation", db_path, agent="unknown")
    with pytest.raises(ValueError, match="1-100"):
        run_task("refund-escalation", db_path, max_steps=0)
    assert not RunStore(db_path).directory.exists()


def test_model_claiming_success_without_actions_still_fails(db_path, monkeypatch):
    import workflowbench.llm_agent as llm

    monkeypatch.setattr(llm, "require_sdk", lambda: None)

    async def claim_success(*args):
        return "Everything is done successfully."

    monkeypatch.setattr(llm, "run_ollama", claim_success)
    record = run_task("refund-escalation", db_path, agent="ollama", model="test-model")
    assert record.status == "completed"
    assert not record.success
    assert record.evaluation.score == 0


@pytest.mark.parametrize("timeout", [False, True])
def test_provider_failures_are_saved_without_sensitive_error_text(db_path, monkeypatch, timeout):
    import workflowbench.llm_agent as llm

    monkeypatch.setattr(llm, "require_sdk", lambda: None)

    async def fail(*args):
        if timeout:
            raise TimeoutError()
        raise RuntimeError("private-test-token-must-not-be-logged")

    monkeypatch.setattr(llm, "run_ollama", fail)
    record = run_task("refund-escalation", db_path, agent="ollama", model="test-model")
    assert not record.success
    assert record.status == ("timeout" if timeout else "error")
    assert "private-test-token" not in record.model_dump_json()
    assert RunStore(db_path).get().id == record.id


def test_sdk_agent_executes_tools_against_a_fake_model(db_path):
    ai = pytest.importorskip("ai")
    from workflowbench.llm_agent import run_ollama

    instructions = get_task("refund-escalation").instructions
    fake = ai.testing.FakeModel([
        ai.user_message(instructions),
        ai.assistant_message("Searching.", ai.testing.tool_call("search_tickets", q="Rahul Mehta")),
        ai.assistant_message("Updating.", ai.testing.tool_call("set_priority", ticket_id=109, priority="urgent")),
        ai.assistant_message("Finished."),
    ])
    tools = ToolExecutor(TicketService(db_path))
    output = asyncio.run(run_ollama(instructions, tools, "test-model", model_override=fake))
    assert "Finished" in output
    assert [action.tool for action in tools.actions] == ["search_tickets", "set_priority"]
    assert evaluate_task("refund-escalation", db_path).success


def test_sdk_tool_budget_stops_a_model_loop(db_path):
    ai = pytest.importorskip("ai")
    from workflowbench.llm_agent import run_ollama

    instructions = get_task("refund-escalation").instructions
    fake = ai.testing.FakeModel([
        ai.user_message(instructions),
        ai.assistant_message("Search.", ai.testing.tool_call("search_tickets", q="Rahul")),
        ai.assistant_message("Inspect.", ai.testing.tool_call("get_ticket", ticket_id=109)),
        ai.assistant_message("Done."),
    ])
    tools = ToolExecutor(TicketService(db_path), max_steps=1)
    with pytest.raises(StepLimit):
        asyncio.run(run_ollama(instructions, tools, "test-model", model_override=fake))
    assert len(tools.actions) == 1


def test_sdk_can_recover_after_a_missing_ticket(db_path):
    ai = pytest.importorskip("ai")
    from workflowbench.llm_agent import run_ollama

    instructions = get_task("refund-escalation").instructions
    fake = ai.testing.FakeModel([
        ai.user_message(instructions),
        ai.assistant_message("Inspecting.", ai.testing.tool_call("get_ticket", ticket_id=12345)),
        ai.assistant_message("Searching instead.", ai.testing.tool_call("search_tickets", q="Rahul")),
        ai.assistant_message("Updating the found ticket.", ai.testing.tool_call("set_priority", ticket_id=109, priority="urgent")),
        ai.assistant_message("Updated successfully."),
    ])
    tools = ToolExecutor(TicketService(db_path))
    asyncio.run(run_ollama(instructions, tools, "test-model", model_override=fake))
    assert tools.actions[0].success is False
    assert tools.actions[1].tool == "search_tickets"
    assert tools.actions[2].success is True
    assert evaluate_task("refund-escalation", db_path).success
