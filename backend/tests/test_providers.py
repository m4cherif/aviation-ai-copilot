"""Provider adapters against stubbed SDK clients. No network access, no real model."""

from __future__ import annotations

from types import SimpleNamespace as NS
from typing import Any

import anthropic
import httpx
import openai
import pytest
from aviation_copilot.agent.prompts import IntentOutput
from aviation_copilot.config import Settings
from aviation_copilot.providers import create_provider
from aviation_copilot.providers.anthropic_provider import AnthropicProvider
from aviation_copilot.providers.base import Message, ProviderError, ToolCall, ToolDefinition
from aviation_copilot.providers.openai_provider import OpenAIProvider
from pydantic import ValidationError

TOOL = ToolDefinition("t", "d", {"type": "object", "properties": {}})
REQUEST: Any = httpx.Request("POST", "http://test")


class Recorder:
    def __init__(self, result: Any):
        self.result = result
        self.request: dict[str, Any] = {}

    def create(self, **request: Any) -> Any:
        self.request = request
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def claude(result: Any) -> tuple[AnthropicProvider, Recorder]:
    recorder = Recorder(result)
    return AnthropicProvider("m", "k", client=NS(messages=recorder)), recorder


def gpt(result: Any, name: str = "openai") -> tuple[OpenAIProvider, Recorder]:
    recorder = Recorder(result)
    client = NS(chat=NS(completions=recorder))
    return OpenAIProvider("m", "k", name=name, client=client), recorder


def claude_response(stop: str, *content: Any) -> Any:
    usage = NS(
        input_tokens=5, output_tokens=3, cache_read_input_tokens=2, cache_creation_input_tokens=None
    )
    return NS(stop_reason=stop, content=list(content), usage=usage)


def gpt_response(finish: str, text: str | None = None, calls: Any = None) -> Any:
    message = NS(content=text, tool_calls=calls, refusal=None)
    usage = NS(prompt_tokens=5, completion_tokens=3)
    return NS(choices=[NS(finish_reason=finish, message=message)], usage=usage)


def test_anthropic_tool_round_trip() -> None:
    block = NS(type="tool_use", id="a", name="t", input={"x": 1})
    provider, recorder = claude(claude_response("tool_use", block))
    result = provider.generate("s", [Message("user", "q")], tools=[TOOL])
    assert result.tool_calls == (ToolCall("a", "t", {"x": 1}),)
    assert result.input_tokens == 7
    history = [
        Message("user", "q"),
        Message("assistant", tool_calls=result.tool_calls, raw=result.raw),
        Message("tool", "r1", tool_call_id="a"),
        Message("tool", "r2", tool_call_id="b", is_error=True),
    ]
    provider.generate("s", history, output_schema=IntentOutput)
    sent = recorder.request["messages"]
    assert sent[1]["content"] is result.raw
    assert [b["tool_use_id"] for b in sent[2]["content"]] == ["a", "b"]
    assert recorder.request["output_config"]["format"]["type"] == "json_schema"
    assert "tool_choice" not in recorder.request


def test_openai_tool_round_trip() -> None:
    call = NS(type="function", id="a", function=NS(name="t", arguments='{"x": 1}'))
    broken = NS(type="function", id="b", function=NS(name="t", arguments="{"))
    provider, recorder = gpt(gpt_response("tool_calls", calls=[call, broken]))
    result = provider.generate("s", [Message("user", "q")], tools=[TOOL])
    assert result.tool_calls[0].arguments == {"x": 1}
    assert result.tool_calls[1].arguments == {"_invalid_json": True}
    assert "max_completion_tokens" in recorder.request
    compatible, other = gpt(gpt_response("stop", "ok"), "openai_compatible")
    compatible.generate("s", [Message("user", "q")])
    assert "max_tokens" in other.request


@pytest.mark.parametrize(
    ("status", "kind"),
    [(401, "authentication"), (429, "rate_limit"), (400, "invalid_request"), (503, "server")],
)
def test_http_errors_are_mapped_without_details(status: int, kind: str) -> None:
    for sdk, build in ((anthropic, claude), (openai, gpt)):
        classes = {
            401: "AuthenticationError",
            429: "RateLimitError",
            400: "BadRequestError",
            503: "InternalServerError",
        }
        error = getattr(sdk, classes[status])(
            "bad key sk-secret", response=httpx.Response(status, request=REQUEST), body=None
        )
        provider, _ = build(error)
        with pytest.raises(ProviderError) as caught:
            provider.generate("s", [Message("user", "q")])
        assert caught.value.kind == kind
        assert "sk-secret" not in str(caught.value)


@pytest.mark.parametrize(
    ("result", "kind"),
    [(anthropic.APITimeoutError(REQUEST), "timeout"), (claude_response("refusal"), "refusal"),
     (claude_response("max_tokens"), "truncated"),
     (claude_response("schema_enforcement_failed"), "invalid_output")],
)  # fmt: skip
def test_anthropic_stop_reasons(result: Any, kind: str) -> None:
    with pytest.raises(ProviderError) as caught:
        claude(result)[0].generate("s", [Message("user", "q")])
    assert caught.value.kind == kind


@pytest.mark.parametrize(
    ("result", "kind"),
    [(openai.APITimeoutError(REQUEST), "timeout"), (gpt_response("content_filter"), "refusal"),
     (gpt_response("length"), "truncated"), (NS(choices=[], usage=None), "invalid_output")],
)  # fmt: skip
def test_openai_finish_reasons(result: Any, kind: str) -> None:
    with pytest.raises(ProviderError) as caught:
        gpt(result)[0].generate("s", [Message("user", "q")])
    assert caught.value.kind == kind


def config(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def test_provider_is_created_only_when_configured() -> None:
    assert create_provider(config()) is None
    provider = create_provider(
        config(llm_provider="anthropic", llm_model="m", anthropic_api_key="k")
    )
    assert provider is not None
    assert (provider.name, provider.model) == ("anthropic", "m")
    local = create_provider(
        config(
            llm_provider="openai_compatible", llm_model="m", llm_base_url="http://localhost:1/v1"
        )
    )
    assert local is not None
    assert local.name == "openai_compatible"


@pytest.mark.parametrize(
    "values",
    [
        {"llm_provider": "openai", "llm_model": "m"},
        {"llm_provider": "anthropic", "anthropic_api_key": "k"},
        {"llm_provider": "openai_compatible", "llm_model": "m"},
        {"llm_provider": "other"},
    ],
)
def test_incomplete_configuration_is_rejected(values: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        config(**values)


def test_keys_are_masked() -> None:
    assert "topsecret" not in repr(config(anthropic_api_key="topsecret"))
