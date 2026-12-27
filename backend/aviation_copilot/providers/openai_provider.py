"""Chat Completions adapter for OpenAI and compatible servers (including local ones)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import openai
from pydantic import BaseModel

from aviation_copilot.providers.base import (
    LLMResult,
    Message,
    ProviderError,
    ToolCall,
    ToolDefinition,
    parse_arguments,
)


def _message(m: Message) -> dict[str, Any]:
    if m.role == "tool":
        return {"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content}
    if m.role == "assistant" and m.tool_calls:
        return {
            "role": "assistant",
            "content": m.content or None,
            "tool_calls": [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
                }
                for c in m.tool_calls
            ],
        }
    return {"role": m.role, "content": m.content}


class OpenAIProvider:
    def __init__(
        self,
        model: str,
        api_key: str,
        *,
        name: str = "openai",
        base_url: str | None = None,
        timeout: float = 60,
        max_retries: int = 1,
        max_output_tokens: int = 16_000,
        effort: str | None = None,
        client: Any = None,
    ):
        self.name = name
        self.model = model
        self._max_tokens = max_output_tokens
        self._effort = effort
        self._timeout = timeout
        self._client = client or openai.OpenAI(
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
        # Compatible servers usually know only the older name of the output limit.
        limit = "max_completion_tokens" if self.name == "openai" else "max_tokens"
        request: dict[str, Any] = {
            "model": self.model,
            limit: self._max_tokens,
            "messages": [{"role": "system", "content": system}, *(_message(m) for m in messages)],
            "timeout": timeout or self._timeout,
        }
        if self._effort:
            request["reasoning_effort"] = self._effort
        if tools:
            request["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in tools
            ]
        if output_schema is not None:
            request["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": output_schema.__name__,
                    "schema": output_schema.model_json_schema(),
                    "strict": True,
                },
            }
        try:
            response = self._client.chat.completions.create(**request)
        except (openai.AuthenticationError, openai.PermissionDeniedError) as error:
            raise ProviderError("authentication", "The provider rejected the API key") from error
        except openai.RateLimitError as error:
            raise ProviderError("rate_limit", "Provider rate limit or quota reached") from error
        except openai.APITimeoutError as error:
            raise ProviderError("timeout", "The provider request timed out") from error
        except openai.APIConnectionError as error:
            raise ProviderError("connection", "The provider is not reachable") from error
        except openai.APIStatusError as error:
            if error.status_code >= 500:
                raise ProviderError("server", "The provider returned a server error") from error
            raise ProviderError(
                "invalid_request", f"The provider rejected the request (HTTP {error.status_code})"
            ) from error
        if not response.choices:
            raise ProviderError("invalid_output", "The provider returned no choices")
        choice = response.choices[0]
        if choice.finish_reason == "content_filter" or getattr(choice.message, "refusal", None):
            raise ProviderError("refusal", "The model declined the request")
        if choice.finish_reason == "length":
            raise ProviderError("truncated", "The model output reached the token limit")
        usage = response.usage
        return LLMResult(
            text=choice.message.content or "",
            tool_calls=tuple(
                ToolCall(c.id, c.function.name, parse_arguments(c.function.arguments))
                for c in choice.message.tool_calls or []
                if c.type == "function"
            ),
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )
