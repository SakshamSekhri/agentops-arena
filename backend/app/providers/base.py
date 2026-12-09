"""The small provider contract shared by the single agent engine."""

from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderError(Exception):
    """A sanitized provider failure safe to return to the browser."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Reply:
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0
    native: Any = None

    def message(self) -> dict:
        return {"role": "assistant", "content": self.text, "calls": self.calls, "native": self.native}


class Provider(Protocol):
    async def models(self) -> list[str]: ...
    async def complete(self, model: str, messages: list[dict], tools: list[dict], *, probe: bool = False) -> Reply: ...
    async def close(self) -> None: ...


PROBE_TOOL = {
    "name": "arena_capability_probe",
    "description": "Confirm function calling is supported.",
    "parameters": {
        "type": "object",
        "properties": {"status": {"type": "string", "description": "Optional probe confirmation."}},
    },
}


async def verify_model(provider: Provider, model: str) -> None:
    if model not in await provider.models():
        raise ProviderError("The selected model is not available to this API account. Refresh the model list.")
    try:
        reply = await provider.complete(
            model,
            [{"role": "user", "content": "Call arena_capability_probe once."}],
            [PROBE_TOOL],
            probe=True,
        )
    except ProviderError as error:
        # Some models support standard AUTO tool calling but reject forced tool_choice / mode=ANY.
        if "400" not in str(error) and "rejected" not in str(error).lower():
            raise
        reply = await provider.complete(
            model,
            [{"role": "user", "content": "Call the arena_capability_probe tool now. Do not reply with plain text."}],
            [PROBE_TOOL],
            probe=False,
        )
    if not any(call.name == PROBE_TOOL["name"] for call in reply.calls):
        raise ProviderError("This model did not pass the tool-calling preflight. Choose another model.")


def safe_error(error: Exception) -> ProviderError:
    code = getattr(error, "status_code", None) or getattr(error, "code", None)
    text = str(error).lower()
    if code in (401, 403):
        return ProviderError("Provider authentication failed. Check the server API key and account access.")
    if code == 429:
        return ProviderError("Provider quota or rate limit reached after bounded retries. Try again later.")
    if code == 404:
        return ProviderError("Provider could not find this model (404). It may be retired or unavailable; refresh models or choose another.")
    if code == 400:
        if any(word in text for word in ("decommission", "deprecated", "retired", "no longer supported")):
            return ProviderError("Provider retired or deprecated this model (400). Refresh models or choose another model.")
        if any(word in text for word in ("tool", "function", "schema", "tool_choice")):
            return ProviderError("Model rejected the tool-calling request (400). Choose a tool-capable chat model.")
        return ProviderError("Provider rejected this model or request (400). Refresh models or choose another model.")
    if code == 503:
        return ProviderError("Provider model is temporarily overloaded (503). Try again later or choose another model.")
    if code == 504:
        return ProviderError("Provider timed out before responding (504). Try a faster model such as flash-lite.")
    return ProviderError("Cloud provider request failed. Check service availability and server configuration.")
