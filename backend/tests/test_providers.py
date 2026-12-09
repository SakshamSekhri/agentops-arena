"""Independent wire/translation tests for the official cloud SDK adapters."""

import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from google.genai import types
from groq import AsyncGroq

from backend.app.providers.base import PROBE_TOOL, ProviderError, Reply, ToolCall, safe_error, verify_model
from backend.app.providers.groq_provider import GroqProvider, is_supported_groq_model
from backend.app.providers.gemini_provider import GeminiProvider, is_supported_gemini_model

TOOL={"name":"get_ticket","description":"Read a ticket","parameters":{
    "type":"object","properties":{"ticket_id":{"type":"integer"}},"required":["ticket_id"]}}


def test_groq_sdk_wire_translation_multiple_calls_usage_and_tool_roundtrip():
    requests=[]
    def respond(request):
        body=json.loads(request.content);requests.append(body)
        return httpx.Response(200,json={"id":"completion","object":"chat.completion","created":1,
            "model":"test-model","choices":[{"index":0,"finish_reason":"tool_calls","message":{
            "role":"assistant","content":None,"tool_calls":[
                {"id":"a","type":"function","function":{"name":"get_ticket","arguments":'{"ticket_id":109}'}},
                {"id":"b","type":"function","function":{"name":"get_ticket","arguments":"broken json"}}]}}],
            "usage":{"prompt_tokens":12,"completion_tokens":5,"total_tokens":17}})
    async def scenario():
        client=AsyncGroq(api_key="mock-not-a-secret",max_retries=0,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)))
        provider=GroqProvider("mock-not-a-secret",client=client)
        messages=[{"role":"system","content":"Support tools"},{"role":"user","content":"Inspect"},
                  {"role":"assistant","content":"","calls":[ToolCall("old","get_ticket",{"ticket_id":109})]},
                  {"role":"tool","call_id":"old","name":"get_ticket","content":'{"ok":true}'}]
        result=await provider.complete("test-model",messages,[TOOL])
        await provider.close()
        assert len(result.calls)==2 and result.calls[0].arguments=={"ticket_id":109}
        assert "invalid_arguments" in result.calls[1].arguments
        assert result.input_tokens==12 and result.output_tokens==5
    asyncio.run(scenario())
    assert requests[0]["messages"][-1]["tool_call_id"]=="old"
    assert requests[0]["tools"][0]["function"]["name"]=="get_ticket"


def test_groq_rate_limit_errors_are_sanitized_and_do_not_retry_forever():
    attempts=[]
    def respond(request):
        attempts.append(1)
        return httpx.Response(429,json={"error":{"message":"secret-provider-body-must-not-leak"}})
    async def scenario():
        client=AsyncGroq(api_key="mock",max_retries=0,http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)))
        provider=GroqProvider("mock",client=client)
        with pytest.raises(ProviderError,match="quota or rate limit") as error:
            await provider.complete("test-model",[{"role":"user","content":"test"}],[TOOL])
        assert "secret-provider-body" not in str(error.value)
        await provider.close()
    asyncio.run(scenario())
    assert len(attempts)==1


def test_gemini_keeps_native_signature_and_groups_multiple_function_results():
    native=types.Content(role="model",parts=[types.Part(function_call=types.FunctionCall(
        id="a",name="get_ticket",args={"ticket_id":109}),thought_signature=b"opaque-signature")])
    result_content=types.Content(role="model",parts=[types.Part(text="Done")])
    generate=AsyncMock(return_value=NS(candidates=[NS(content=result_content)],usage_metadata=NS(
        prompt_token_count=12,candidates_token_count=4,thoughts_token_count=2)))
    client=NS(aio=NS(models=NS(generate_content=generate),aclose=AsyncMock()),close=Mock())
    provider=GeminiProvider("mock",client=client)
    async def scenario():
        result=await provider.complete("test-model",[
            {"role":"system","content":"Support tools"},{"role":"user","content":"Inspect"},
            {"role":"assistant","content":"","native":native},
            {"role":"tool","call_id":"a","name":"get_ticket","content":'{"ok":true}'},
            {"role":"tool","call_id":"b","name":"get_ticket","content":'{"ok":false}'}],[TOOL])
        assert result.text=="Done" and result.output_tokens==6
        await provider.close()
    asyncio.run(scenario())
    args=generate.call_args.kwargs
    assert args["contents"][1] is native
    assert args["contents"][1].parts[0].thought_signature==b"opaque-signature"
    assert len(args["contents"][2].parts)==2
    assert args["config"].automatic_function_calling.disable
    assert client.close.called


def test_gemini_function_call_normalization():
    content=types.Content(role="model",parts=[types.Part(function_call=types.FunctionCall(
        name="get_ticket",args={"ticket_id":109}))])
    client=NS(aio=NS(models=NS(generate_content=AsyncMock(return_value=NS(candidates=[NS(content=content)],usage_metadata=None))),
        aclose=AsyncMock()),close=Mock())
    async def scenario():
        provider=GeminiProvider("mock",client=client)
        result=await provider.complete("test-model",[{"role":"user","content":"Read ticket"}],[TOOL])
        assert result.calls[0].arguments=={"ticket_id":109}
        assert result.calls[0].id.startswith("call_")
        assert result.native is content
        await provider.close()
    asyncio.run(scenario())


def test_preflight_rejects_unavailable_or_non_tool_model():
    async def scenario():
        provider=NS(models=AsyncMock(return_value=["available"]),complete=AsyncMock(return_value=Reply("No call")))
        with pytest.raises(ProviderError,match="not available"):
            await verify_model(provider,"missing")
        with pytest.raises(ProviderError,match="preflight"):
            await verify_model(provider,"available")
    asyncio.run(scenario())


def test_preflight_probe_schema_and_auto_fallback():
    assert "additionalProperties" not in PROBE_TOOL["parameters"]
    assert PROBE_TOOL["parameters"]["properties"]

    async def scenario():
        calls = []

        async def complete(model, messages, tools, *, probe=False):
            calls.append(probe)
            if probe:
                raise ProviderError("Provider rejected this model or request (400).")
            return Reply(calls=[ToolCall("p1", "arena_capability_probe", {"status": "ok"})])

        provider = NS(models=AsyncMock(return_value=["auto-only"]), complete=complete)
        await verify_model(provider, "auto-only")
        assert calls == [True, False]

    asyncio.run(scenario())


def test_model_filtering_and_sanitized_400_404_messages():
    assert is_supported_groq_model("openai/gpt-oss-20b")
    assert is_supported_groq_model("qwen/qwen3.8-27b")
    assert not is_supported_groq_model("allam-2-7b")
    assert not is_supported_groq_model("whisper-large-v3")
    assert not is_supported_groq_model("meta-llama/llama-guard-4-12b")
    assert not is_supported_groq_model("groq/compound")
    assert is_supported_gemini_model("gemini-3.5-flash-lite")
    assert is_supported_gemini_model("gemini-3.1-flash-lite")
    assert is_supported_gemini_model("gemini-4-hydrogen")
    assert not is_supported_gemini_model("gemini-3.5-flash")
    assert not is_supported_gemini_model("gemini-3.6-flash")
    assert not is_supported_gemini_model("gemini-3.7-flash")
    assert not is_supported_gemini_model("gemini-3.8-flash")
    assert not is_supported_gemini_model("gemini-2.5-flash")
    assert not is_supported_gemini_model("gemini-4-argon")
    assert not is_supported_gemini_model("antigravity-preview-latest")
    assert not is_supported_gemini_model("gemma-3-27b-it")
    assert not is_supported_gemini_model("gemini-2.5-flash-preview-tts")

    err_404 = safe_error(NS(status_code=404, __str__=lambda self: "secret"))
    assert "404" in str(err_404)
    err_503 = safe_error(NS(code=503))
    assert "503" in str(err_503)
    err_504 = safe_error(NS(code=504))
    assert "504" in str(err_504)
    err_tool = safe_error(Exception("tool calling not supported"))
    err_tool.args = ("tool calling not supported",)
    tool_msg = safe_error(type("E", (Exception,), {"status_code": 400})("Invalid tool schema for secret-model"))
    assert "tool-calling" in str(tool_msg) and "secret-model" not in str(tool_msg)
