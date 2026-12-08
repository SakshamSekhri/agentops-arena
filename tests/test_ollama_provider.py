"""Ollama wire compatibility without a server, credentials, or model download."""

import asyncio
import json

import httpx
import pytest

ai = pytest.importorskip("ai")

from workflowbench.agent_tools import ToolExecutor
from workflowbench.grading import evaluate_task
from workflowbench.llm_agent import run_ollama
from workflowbench.ollama_provider import OllamaNativeProvider, reply_parts
from workflowbench.seed import seed_database
from workflowbench.tasks import get_task
from workflowbench.tickets import TicketService


def test_complete_json_action_is_normalized_for_declared_tools_only():
    content = json.dumps({"type": "function", "function": "search_tickets", "parameters": {"q": "Rahul"}})
    text, calls = reply_parts({"content": content}, {"search_tickets"})
    assert text == ""
    assert calls == [{"function": {"name": "search_tickets", "arguments": {"q": "Rahul"}}}]


@pytest.mark.parametrize("content", [
    'Here is an example: {"type":"function","function":"search_tickets","parameters":{}}',
    '{"type":"function","function":"execute_sql","parameters":{"sql":"DELETE FROM tickets"}}',
    '{"type":"function","function":"search_tickets","parameters":[]}',
    '{"type":"function","function":"search_tickets","parameters":{},"extra":"unexpected"}',
])
def test_prose_unknown_tools_and_invalid_actions_are_not_executed(content):
    text, calls = reply_parts({"content": content}, {"search_tickets"})
    assert text == content
    assert calls == []


def test_native_transport_round_trips_tool_results_through_the_sdk(tmp_path, monkeypatch):
    path = tmp_path / "native.db"
    seed_database(path)
    requests = []
    replies = [
        {"role": "assistant", "content": json.dumps({
            "type": "function", "function": "search_tickets", "parameters": {"q": "Rahul"},
        })},
        {"role": "assistant", "content": "", "tool_calls": [{"function": {
            "name": "set_priority", "arguments": {"ticket_id": 109, "priority": "urgent"},
        }}]},
        {"role": "assistant", "content": "Completed the update."},
    ]

    def respond(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert request.url.path == "/api/chat"
        assert payload["stream"] is False
        assert payload["options"]["temperature"] == 0
        assert payload["options"]["num_ctx"] == 8192
        return httpx.Response(200, json={"message": replies[len(requests) - 1]})

    original_client = httpx.AsyncClient

    def client_factory(*args, **kwargs):
        return original_client(*args, transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client_factory)
    model = ai.Model(id="test-local-model", provider=OllamaNativeProvider(default_base_url="http://local.test/v1"))
    tools = ToolExecutor(TicketService(path))
    output = asyncio.run(run_ollama(
        get_task("refund-escalation").instructions, tools, "test-local-model", model_override=model,
    ))
    assert output == "Completed the update."
    assert len(requests) == 3
    assert requests[1]["messages"][-1]["role"] == "tool"
    assert requests[1]["messages"][-1]["tool_name"] == "search_tickets"
    assert json.loads(requests[1]["messages"][-1]["content"])["ok"] is True
    assert [action.tool for action in tools.actions] == ["search_tickets", "set_priority"]
    assert evaluate_task("refund-escalation", path).success
