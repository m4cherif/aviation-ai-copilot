"""Provider-neutral request and response types."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel

ErrorKind = Literal[
    "authentication",
    "rate_limit",
    "timeout",
    "connection",
    "invalid_request",
    "server",
    "refusal",
    "truncated",
    "invalid_output",
]


class ProviderError(RuntimeError):
    """A provider call failed. The message is safe to show and never contains credentials."""

    def __init__(self, kind: ErrorKind, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant", "tool"]
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    is_error: bool = False
    raw: Any = field(default=None, compare=False)
    """Unmodified provider content of an assistant turn. Replayed as is, because some models
    reject histories whose reasoning blocks were changed."""


@dataclass(frozen=True)
class LLMResult:
    text: str
    tool_calls: tuple[ToolCall, ...]
    input_tokens: int
    output_tokens: int
    raw: Any = None

    def parse[T: BaseModel](self, model: type[T]) -> T:
        text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", self.text)
        try:
            return model.model_validate_json(text)
        except ValueError as error:
            raise ProviderError(
                "invalid_output", "The model did not return the requested JSON structure"
            ) from error


class LLMProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def model(self) -> str: ...

    def generate(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        tools: Sequence[ToolDefinition] = (),
        output_schema: type[BaseModel] | None = None,
        timeout: float | None = None,
    ) -> LLMResult:
        """Run one request. ``output_schema`` requests structured JSON output."""
        ...


def parse_arguments(text: str) -> dict[str, Any]:
    """Decode tool arguments. Invalid JSON becomes an argument error the tool will reject."""
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {"_invalid_json": True}
    return value if isinstance(value, dict) else {"_invalid_json": True}
