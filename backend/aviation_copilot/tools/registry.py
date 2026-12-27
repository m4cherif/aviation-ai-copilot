"""Allowlisted tool registry with validated inputs and outputs."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from aviation_copilot.analytics.database import QueryTimeoutError
from aviation_copilot.analytics.flights import UnknownCodeError
from aviation_copilot.schemas import ToolExecution, ToolOutput

logger = logging.getLogger(__name__)


class ToolInputError(ValueError):
    """Arguments are well-formed but refer to something that does not exist."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    category: str
    input_model: type[BaseModel]
    output_model: type[ToolOutput]
    handler: Callable[[Any], ToolOutput]

    def input_schema(self) -> dict[str, Any]:
        return self.input_model.model_json_schema()


def _validation_message(error: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in error.errors()[:5]
    )


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Duplicate tool: {tool.name}")
        self._tools[tool.name] = tool

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def get(self, name: str) -> Tool:
        return self._tools[name]

    @property
    def tools(self) -> list[Tool]:
        return list(self._tools.values())

    def execute(
        self, name: str, arguments: dict[str, Any]
    ) -> tuple[ToolExecution, ToolOutput | None]:
        """Run one tool. Failures are reported in the execution record, never raised."""
        started = time.perf_counter()
        output: ToolOutput | None = None
        status: Any = "ok"
        message: str | None = None
        tool = self._tools.get(name)
        if tool is None:
            status, message = "rejected", "Unknown tool"
        else:
            try:
                parsed = tool.input_model.model_validate(arguments)
            except ValidationError as error:
                return self._record(
                    name, arguments, "invalid_arguments", started, _validation_message(error)
                ), None
            try:
                output = tool.handler(parsed)
                if type(output) is not tool.output_model:
                    raise TypeError(f"{name} returned {type(output).__name__}")
                if output.no_data:
                    status = "no_data"
            except (ToolInputError, UnknownCodeError) as error:
                status, message = "invalid_arguments", str(error)
            except QueryTimeoutError as error:
                status, message = "timeout", str(error)
            except Exception:
                logger.exception("Tool %s failed", name)
                output = None
                status, message = "error", "The tool failed unexpectedly"
        return self._record(name, arguments, status, started, message), output

    @staticmethod
    def _record(
        name: str, arguments: dict[str, Any], status: Any, started: float, message: str | None
    ) -> ToolExecution:
        duration = (time.perf_counter() - started) * 1000
        logger.info("tool=%s status=%s duration_ms=%.1f", name[:64], status, duration)
        return ToolExecution(
            tool=name[:64],
            arguments=arguments,
            status=status,
            duration_ms=round(duration, 2),
            message=message,
        )
