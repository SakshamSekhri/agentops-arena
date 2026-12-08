"""Native non-streaming Ollama transport for the AI SDK's agent loop.

Older Ollama servers cannot reliably parse streaming tool calls. This adapter
requests a complete response, then emits the SDK's public model events.
"""

import json
from typing import Literal
from uuid import uuid4

import ai
import httpx
from pydantic import BaseModel, ConfigDict, ValidationError


class JsonAction(BaseModel):
    """Exact action envelope emitted by some small/older Ollama models."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["function"]
    function: str
    parameters: dict


def reply_parts(reply: dict, allowed_names: set[str]) -> tuple[str, list[dict]]:
    content = reply.get("content") or ""
    calls = reply.get("tool_calls") or []
    if not calls and content:
        # Accept a whole, strictly validated action object, never code, snippets,
        # fenced blocks, or instructions extracted from arbitrary prose.
        try:
            action = JsonAction.model_validate_json(content)
        except ValidationError:
            pass
        else:
            if action.function in allowed_names:
                return "", [{"function": {"name": action.function, "arguments": action.parameters}}]
    return content, calls


def native_messages(messages) -> list[dict]:
    records = []
    for message in messages:
        if message.role == "tool":
            for result in message.tool_results:
                records.append({"role": "tool", "tool_name": result.tool_name,
                                "content": json.dumps(result.model_input if result.has_model_input else result.result)})
        elif message.role in ("system", "user", "assistant"):
            record = {"role": message.role, "content": message.text}
            if message.tool_calls:
                record["tool_calls"] = [{"function": {
                    "name": call.tool_name, "arguments": json.loads(call.tool_args),
                }} for call in message.tool_calls]
            records.append(record)
    return records


class OllamaNativeProvider(ai.Provider):
    provider_class_id: Literal["workflowbench-ollama-native"] = "workflowbench-ollama-native"
    name: str = "ollama"
    default_base_url: str = "http://127.0.0.1:11434"

    async def stream(self, model, messages, *, tools=None, output_type=None, params=None):
        if output_type is not None:
            raise ValueError("This adapter supports ticket tool calls and plain final answers.")
        root = self.base_url.rstrip("/")
        if root.endswith("/v1"):
            root = root[:-3]
        declarations = [{"type": "function", "function": {
            "name": tool.name, "description": tool.spec.description,
            "parameters": tool.spec.params,
        }} for tool in (tools or []) if tool.kind == "function"]
        payload = {
            "model": model.id, "messages": native_messages(messages),
            "tools": declarations, "stream": False,
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 512},
        }
        async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
            response = await client.post(root + "/api/chat", json=payload)
            response.raise_for_status()
            body = response.json()
        content, calls = reply_parts(body["message"], {tool["function"]["name"] for tool in declarations})
        yield ai.events.StreamStart()
        if content:
            yield ai.events.TextStart()
            yield ai.events.TextDelta(chunk=content)
            yield ai.events.TextEnd()
        for call in calls:
            function = call["function"]
            arguments = function["arguments"]
            if not isinstance(arguments, dict):
                raise ValueError("Ollama returned invalid tool arguments.")
            part = ai.messages.ToolCallPart(
                tool_call_id="call_" + uuid4().hex,
                tool_name=function["name"], tool_args=json.dumps(arguments),
            )
            yield ai.events.ToolStart(tool_call_id=part.tool_call_id, tool_name=part.tool_name)
            yield ai.events.ToolDelta(tool_call_id=part.tool_call_id, chunk=part.tool_args)
            yield ai.events.ToolEnd(tool_call_id=part.tool_call_id, tool_call=part)
        yield ai.events.StreamEnd(finish_reason="tool_call" if calls else "stop", response_model=model.id)
