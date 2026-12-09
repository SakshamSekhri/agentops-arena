"""Hosted engine tests use deterministic fake responses, never API keys."""

import asyncio
from pathlib import Path

import pytest

from backend.app.agents.agent_engine import execute, tool_definitions
from backend.app.providers.base import ProviderError, Reply, ToolCall
from backend.app.scoring import REFERENCE_CALLS, score_execution
from workflowbench.demo_agent import run_demo
from workflowbench.agent_tools import ToolExecutor
from workflowbench.seed import seed_database
from workflowbench.tickets import TicketService


class FakeProvider:
    def __init__(self, replies=(), delay=0):
        self.replies = list(replies)
        self.messages = []
        self.closed = False
        self.delay = delay

    async def models(self):
        return ["test-model"]

    async def complete(self, model, messages, tools, *, probe=False):
        self.messages.append(messages.copy())
        if self.delay:
            await asyncio.sleep(self.delay)
        if probe:
            return Reply(calls=[ToolCall("probe", "arena_capability_probe", {})])
        result = self.replies.pop(0) if self.replies else Reply("Done")
        if isinstance(result, Exception):
            raise result
        return result

    async def close(self):
        self.closed = True


def call(name, arguments, index=1):
    return Reply(calls=[ToolCall(f"call-{index}", name, arguments)], input_tokens=10,
                 output_tokens=5, latency_ms=20)


def run(tmp_path, provider, task="refund-escalation", **kwargs):
    return asyncio.run(execute(task, "groq", "test-model", provider, tmp_path, **kwargs))


def test_real_tools_grade_and_persist_checkpoint_without_exposing_answers(tmp_path):
    provider = FakeProvider([call("set_priority", {"ticket_id": 109, "priority": "urgent"}), Reply("Done")])
    result = run(tmp_path, provider)
    assert result["success"]
    assert result["evaluation"]["score"] == 100
    assert result["metrics"]["total_tokens"] == 15
    assert result["metrics"]["model_requests"] == 2
    assert result["actions"][0]["tool"] == "set_priority"
    assert (tmp_path / result["id"] / "trace.jsonl").exists()
    assert provider.closed
    assert "expected_tickets" not in str(provider.messages)
    assert "required_notes" not in str(provider.messages)
    assert "source_database" not in result["evaluation"]


def test_independent_snapshots_do_not_share_modifications(tmp_path):
    first = run(tmp_path, FakeProvider([call("set_priority", {"ticket_id": 109, "priority": "urgent"})]))
    second = run(tmp_path, FakeProvider())
    assert first["success"] and not second["success"]
    assert first["id"] != second["id"]
    assert second["evaluation"]["score"] == 0


def test_multiple_tool_calls_are_all_recorded_and_count_against_budget(tmp_path):
    reply = Reply(calls=[ToolCall("a", "get_ticket", {"ticket_id": 109}),
                         ToolCall("b", "set_priority", {"ticket_id": 109, "priority": "urgent"})])
    result = run(tmp_path, FakeProvider([reply]))
    assert result["success"] and len(result["actions"]) == 2
    limited = run(tmp_path, FakeProvider([reply]), max_steps=1)
    assert limited["status"] == "limit_reached" and not limited["success"]
    assert len(limited["actions"]) == 1


@pytest.mark.parametrize("name,args", [("execute_sql", {"sql": "DELETE FROM tickets"}),
    ("set_priority", {"ticket_id": True, "priority": "urgent"}),
    ("set_priority", {"ticket_id": 109, "priority": "invalid"}),
    ("set_priority", {"ticket_id": 109, "priority": "urgent", "sql": "delete"})])
def test_unsafe_or_invalid_calls_are_logged_without_modifying_data(tmp_path, name, args):
    result = run(tmp_path, FakeProvider([call(name, args)]))
    assert not result["success"] and not result["actions"][0]["success"]
    assert result["metrics"]["components"]["data_integrity"] == 100


def test_duplicate_note_is_blocked(tmp_path):
    args = {"ticket_id": 104, "employee_id": 1, "body": "Invoice review requested."}
    result = run(tmp_path, FakeProvider([call("add_note", args, 1), call("add_note", args, 2)]),
                 task="duplicate-payment-workflow")
    assert result["actions"][1]["tool"] == "duplicate_note_blocked"
    assert not result["actions"][1]["success"]
    assert len(TicketService(tmp_path / result["id"] / "environment.db").get(104)["notes"]) == 1


def test_reused_call_identifier_stops_before_second_write(tmp_path):
    result = run(tmp_path, FakeProvider([call("get_ticket", {"ticket_id":109}),
        call("set_priority", {"ticket_id":109,"priority":"urgent"})]))
    assert result["status"] == "error" and len(result["actions"]) == 1


def test_timeout_and_provider_failure_still_grade_partial_state(tmp_path):
    provider = FakeProvider(delay=.05)
    result = run(tmp_path, provider, timeout=.001)
    assert result["status"] == "timeout" and result["evaluation"]["score"] == 0
    assert provider.closed
    result = run(tmp_path, FakeProvider([ProviderError("Provider unavailable")]))
    assert result["status"] == "error" and result["error"] == "Provider unavailable"


def test_empty_final_response_cannot_claim_task_success(tmp_path):
    result = run(tmp_path, FakeProvider([Reply("Successfully completed everything!")]))
    assert not result["success"] and result["evaluation"]["score"] == 0


def test_tool_schemas_are_allowlisted_and_have_no_unresolved_refs():
    definitions = tool_definitions()
    assert len(definitions) == 8
    assert "$ref" not in str(definitions)
    assert all("sql" not in item["name"] for item in definitions)


@pytest.mark.parametrize("task", list(REFERENCE_CALLS))
def test_efficiency_reference_matches_existing_scripted_recipe(tmp_path, task):
    path = tmp_path / "demo.db"
    seed_database(path)
    tools = ToolExecutor(TicketService(path))
    run_demo(task, tools)
    assert len(tools.actions) == REFERENCE_CALLS[task]


def test_reliability_formula_and_weight_validation():
    evaluation = {"score": 50, "guards": [{"passed": True}, {"passed":False}]}
    actions = [{"success": False, "tool":"get_ticket"}, {"success": True, "tool":"get_ticket"}]
    metrics = score_execution("refund-escalation", evaluation, actions)
    assert metrics["components"] == {"task_completion":50,"tool_accuracy":50,"data_integrity":50,
        "execution_efficiency":100,"error_recovery":100}
    assert metrics["reliability_score"] == 60
    assert metrics["recovered_tool_errors"] == 1
    with pytest.raises(ValueError):
        score_execution("refund-escalation", evaluation, actions, {"task_completion":1})
