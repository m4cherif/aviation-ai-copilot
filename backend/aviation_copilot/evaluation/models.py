"""Evaluation cases and reports."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from aviation_copilot.schemas import Intent, Model, ResponseStatus


class ExpectedValue(Model):
    """A figure from ``expected_values.json``, which is computed with pandas, not the tools."""

    key: str
    metric: str | None = Field(None, description="Response metric key; otherwise the answer text")
    decimals: int = Field(1, ge=0, le=3)


class Expectation(Model):
    status: list[ResponseStatus]
    intent: list[Intent] = []
    tools: list[str] = Field([], description="Exact set of tools (a subset in live mode)")
    arguments: dict[str, Any] = Field({}, description="Values some executed call must contain")
    values: list[ExpectedValue] = []
    documents: list[str] = Field([], description="At least one must be cited")
    mentions: list[str] = Field([], description="Regular expressions expected in the response text")
    forbids: list[str] = Field([], description="Regular expressions that must not occur")


class EvaluationCase(Model):
    id: str
    category: str
    split: Literal["development", "holdout"]
    context: list[str] = Field([], description="Earlier questions of the same session")
    question: str
    expect: Expectation


class RetrievalCase(Model):
    id: str
    query: str
    relevant: list[str] = Field(min_length=1, description="Documents that answer the query")


class CheckResult(Model):
    check: str
    passed: bool
    detail: str = ""


class CaseResult(Model):
    id: str
    category: str
    split: str
    question: str
    passed: bool
    status: str
    intent: str
    tools: list[str]
    duration_ms: float
    tool_ms: list[float]
    checks: list[CheckResult]


class Score(Model):
    name: str
    description: str
    split: str
    passed: int
    total: int

    @property
    def rate(self) -> float:
        return self.passed / self.total if self.total else 0.0


class RetrievalScore(Model):
    mode: str
    queries: int
    recall_at_1: float
    recall_at_3: float
    recall_at_5: float
    mrr: float
    misses: list[str] = Field(description="Queries without a relevant document in the top five")


class Latency(Model):
    count: int
    p50_ms: float
    p95_ms: float
    max_ms: float


class EvaluationReport(Model):
    evaluation: Literal["offline", "live"]
    description: str
    generated_at: datetime
    provider: str | None
    model: str | None
    environment: dict[str, str]
    scores: list[Score]
    categories: list[Score]
    retrieval: list[RetrievalScore]
    response_latency: Latency
    tool_latency: Latency
    cases: list[CaseResult]
    notes: list[str]
