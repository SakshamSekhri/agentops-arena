"""Official Google Gen AI adapter; preserves native content/thought signatures."""

import json
import time
from uuid import uuid4

from google import genai
from google.genai import types

from .base import Reply, ToolCall, safe_error


_EXCLUDED_GEMINI_TOKENS = (
    "gemma",
    "embed",
    "imagen",
    "veo",
    "tts",
    "-image",
    "robotics",
    "computer-use",
    "deep-research",
    "nano-banana",
    "native-audio",
    "aqa",
    "antigravity-preview",
    "gemini-2.5-",
    "gemini-4-argon",
    "gemini-4-carbon",
    "gemini-4-neon",
    "gemini-omni",
)


_EXCLUDED_GEMINI_MODELS = frozenset({
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
})


def is_supported_gemini_model(model_name: str) -> bool:
    lowered = model_name.lower()
    if lowered in _EXCLUDED_GEMINI_MODELS:
        return False
    return not any(token in lowered for token in _EXCLUDED_GEMINI_TOKENS)


class GeminiProvider:
    def __init__(self, api_key: str, *, client=None):
        self.client = client or genai.Client(api_key=api_key, http_options=types.HttpOptions(
            timeout=30000, retry_options=types.HttpRetryOptions(attempts=3, initial_delay=1, max_delay=4)))

    async def models(self):
        try:
            models = []
            async for model in await self.client.aio.models.list():
                if "generateContent" in (model.supported_actions or []):
                    name = model.name.removeprefix("models/")
                    if is_supported_gemini_model(name):
                        models.append(name)
            return sorted(models)
        except Exception as error:
            raise safe_error(error) from None

    async def complete(self, model, messages, tools, *, probe=False):
        contents = []
        system = "\n".join(message["content"] for message in messages if message["role"] == "system")
        for message in messages:
            role = message["role"]
            if role == "system":
                continue
            if role == "assistant":
                # Return exactly the provider content, including opaque signatures.
                contents.append(message["native"])
            elif role == "tool":
                part = types.Part(function_response=types.FunctionResponse(
                    id=message["call_id"], name=message["name"], response=json.loads(message["content"])))
                if contents and contents[-1].role == "user" and any(p.function_response for p in contents[-1].parts):
                    contents[-1].parts.append(part)
                else:
                    contents.append(types.Content(role="user", parts=[part]))
            else:
                contents.append(types.Content(role="user", parts=[types.Part(text=message["content"])]))
        declarations = [types.FunctionDeclaration(name=tool["name"], description=tool["description"],
                                                 parameters_json_schema=tool["parameters"]) for tool in tools]
        started = time.perf_counter()
        try:
            response = await self.client.aio.models.generate_content(
                model=model, contents=contents, config=types.GenerateContentConfig(
                    system_instruction=system or None, temperature=0, max_output_tokens=2048,
                    tools=[types.Tool(function_declarations=declarations)],
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(
                        mode="ANY" if probe else "AUTO",
                        allowed_function_names=[tools[0]["name"]] if probe else None))))
            if not response.candidates or not response.candidates[0].content:
                raise ValueError("No candidate content")
            content = response.candidates[0].content
            text = "".join(part.text or "" for part in content.parts or [] if not part.thought)
            calls = [ToolCall(part.function_call.id or "call_" + uuid4().hex,
                              part.function_call.name, dict(part.function_call.args or {}))
                     for part in content.parts or [] if part.function_call]
            usage = response.usage_metadata
            return Reply(text, calls, getattr(usage, "prompt_token_count", 0) or 0,
                         (getattr(usage, "candidates_token_count", 0) or 0) +
                         (getattr(usage, "thoughts_token_count", 0) or 0),
                         (time.perf_counter() - started) * 1000, content)
        except Exception as error:
            raise safe_error(error) from None

    async def close(self):
        await self.client.aio.aclose()
        self.client.close()
