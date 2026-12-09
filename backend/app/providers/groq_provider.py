"""Official Groq SDK adapter, including multi-call response normalization."""

import json
import time

from groq import AsyncGroq

from .base import Reply, ToolCall, safe_error


_EXCLUDED_GROQ_TOKENS = (
    "whisper",
    "tts",
    "orpheus",
    "playai",
    "guard",
    "safeguard",
    "compound",
    "embed",
    "allam",
)


def is_supported_groq_model(model_id: str) -> bool:
    lowered = model_id.lower()
    return not any(token in lowered for token in _EXCLUDED_GROQ_TOKENS)


class GroqProvider:
    def __init__(self, api_key: str, *, client=None):
        self.client = client or AsyncGroq(api_key=api_key, timeout=30, max_retries=2)

    async def models(self):
        try:
            result = await self.client.models.list()
            return sorted(
                model.id
                for model in result.data
                if getattr(model, "active", True) and is_supported_groq_model(model.id)
            )
        except Exception as error:
            raise safe_error(error) from None

    async def complete(self, model, messages, tools, *, probe=False):
        records = []
        for message in messages:
            record = {"role": message["role"], "content": message.get("content") or ""}
            if message["role"] == "assistant" and message.get("calls"):
                record["tool_calls"] = [{"id": call.id, "type": "function", "function": {
                    "name": call.name, "arguments": json.dumps(call.arguments)}} for call in message["calls"]]
            if message["role"] == "tool":
                record["tool_call_id"] = message["call_id"]
            records.append(record)
        started = time.perf_counter()
        try:
            response = await self.client.chat.completions.create(
                model=model, messages=records, temperature=0, max_completion_tokens=1024,
                tools=[{"type": "function", "function": tool} for tool in tools],
                tool_choice=({"type": "function", "function": {"name": tools[0]["name"]}} if probe else "auto"),
            )
            message = response.choices[0].message
            calls = []
            for call in message.tool_calls or []:
                try:
                    arguments = json.loads(call.function.arguments)
                    if not isinstance(arguments, dict):
                        raise ValueError()
                except (ValueError, TypeError):
                    arguments = {"invalid_arguments": "Expected a JSON object"}
                calls.append(ToolCall(call.id, call.function.name, arguments))
            usage = response.usage
            return Reply(message.content or "", calls, getattr(usage, "prompt_tokens", 0) or 0,
                         getattr(usage, "completion_tokens", 0) or 0,
                         (time.perf_counter() - started) * 1000)
        except Exception as error:
            raise safe_error(error) from None

    async def close(self):
        await self.client.close()
