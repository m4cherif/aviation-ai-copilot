"""Anthropic Messages API adapter."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import anthropic
from pydantic import BaseModel

from aviation_copilot.providers.base import (
    LLMResult,
    Message,
    ProviderError,
    ToolCall,
    ToolDefinition,
)


def _messages(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Convert to API messages. Consecutive tool results share one user message."""
    result: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": m.tool_call_id,
                "content": m.content,
                "is_error": m.is_error,
            }
            last = result[-1] if result else None
            if last and last["role"] == "user" and isinstance(last["content"], list):
                last["content"].append(block)
            else:
                result.append({"role": "user", "content": [block]})
        elif m.role == "assistant" and m.raw is not None:
            result.append({"role": "assistant", "content": m.raw})
        else:
            result.append({"role": m.role, "content": m.content})
    return result


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        model: str,
        api_key: str,
        *,
        base_url: str | None = None,
        timeout: float = 60,
        max_retries: int = 1,
        max_output_tokens: int = 16_000,
        effort: str | None = None,
        client: Any = None,
    ):
        self.model = model
        self._max_tokens = max_output_tokens
        self._effort = effort
        self._timeout = timeout
        self._client = client or anthropic.Anthropic(
            api_key=api_key, base_url=base_url, timeout=timeout, max_retries=max_retries
        )

    def generate(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        tools: Sequence[ToolDefinition] = (),
        output_schema: type[BaseModel] | None = None,
        timeout: float | None = None,
    ) -> LLMResult:
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "system": system,
            "messages": _messages(messages),
            "cache_control": {"type": "ephemeral"},
            "timeout": timeout or self._timeout,
        }
        if tools:
            request["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in tools
            ]
        config: dict[str, Any] = {}
        if self._effort:
            config["effort"] = self._effort
        if output_schema is not None:
            config["format"] = {"type": "json_schema", "schema": output_schema.model_json_schema()}
        if config:
            request["output_config"] = config
        try:
            response = self._client.messages.create(**request)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
            raise ProviderError("authentication", "Anthropic rejected the API key") from error
        except anthropic.RateLimitError as error:
            raise ProviderError("rate_limit", "Anthropic rate limit reached") from error
        except anthropic.APITimeoutError as error:
            raise ProviderError("timeout", "The Anthropic request timed out") from error
        except anthropic.APIConnectionError as error:
            raise ProviderError("connection", "Anthropic is not reachable") from error
        except anthropic.APIStatusError as error:
            if error.status_code >= 500:
                raise ProviderError("server", "Anthropic returned a server error") from error
            raise ProviderError(
                "invalid_request", f"Anthropic rejected the request (HTTP {error.status_code})"
            ) from error
        if response.stop_reason == "refusal":
            raise ProviderError("refusal", "The model declined the request")
        if response.stop_reason == "max_tokens":
            raise ProviderError("truncated", "The model output reached the token limit")
        if response.stop_reason not in ("end_turn", "tool_use", "stop_sequence"):
            raise ProviderError("invalid_output", "The model stopped without a usable output")
        usage = response.usage
        return LLMResult(
            text="".join(b.text for b in response.content if b.type == "text"),
            tool_calls=tuple(
                ToolCall(b.id, b.name, dict(b.input))
                for b in response.content
                if b.type == "tool_use" and response.stop_reason == "tool_use"
            ),
            input_tokens=usage.input_tokens
            + (usage.cache_read_input_tokens or 0)
            + (usage.cache_creation_input_tokens or 0),
            output_tokens=usage.output_tokens,
            raw=response.content,
        )
