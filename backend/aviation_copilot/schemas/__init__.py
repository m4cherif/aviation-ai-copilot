"""Typed schemas shared by the tools, the agent, the API and the frontend."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Scalar = str | int | float | bool | None


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DataKind(StrEnum):
    HISTORICAL_PUBLIC = "historical_public"
    SYNTHETIC = "synthetic"
    OPTIMIZATION_RESULT = "optimization_result"
    KNOWLEDGE = "knowledge"


class Mode(StrEnum):
    STATIC = "static"
    OFFLINE = "offline"
    LIVE = "live"


class Intent(StrEnum):
    FLIGHT_ANALYTICS = "flight_analytics"
    KNOWLEDGE = "knowledge"
    OPTIMIZATION = "optimization"
    COMBINED = "combined"
    REPORT = "report"
    CLARIFICATION = "clarification"
    UNSUPPORTED = "unsupported"


class Provenance(Model):
    dataset_id: str
    name: str
    kind: DataKind
    source: str
    license: str
    coverage: str


class Metric(Model):
    key: str
    label: str
    value: float | int | None
    unit: str = Field(description="'' for counts, otherwise e.g. '%', 'min', 'cost units'")
    note: str | None = None
    evidence_id: str | None = None


class Column(Model):
    key: str
    label: str
    unit: str = ""
    numeric: bool = False


class Table(Model):
    id: str
    title: str
    columns: list[Column]
    rows: list[dict[str, Scalar]]
    note: str | None = None
    evidence_id: str | None = None


class Series(Model):
    key: str
    label: str


class Chart(Model):
    id: str
    title: str
    kind: Literal["bar", "line"]
    x_key: str
    series: list[Series] = Field(min_length=1)
    unit: str
    data: list[dict[str, Scalar]]
    horizontal: bool = False
    evidence_id: str | None = None


class Passage(Model):
    """A retrieved knowledge chunk."""

    chunk_id: str
    document_id: str
    title: str
    section: str
    text: str
    category: str
    source: str
    license: str
    version: str
    similarity: float | None = Field(description="Cosine similarity; null in keyword-only mode")
    keyword_score: float
    origin: Literal["bundled", "user"] = "bundled"


class ToolOutput(Model):
    """Base of every tool output. Subclasses add their typed data."""

    summary: str
    findings: list[str] = []
    recommendations: list[str] = []
    limitations: list[str] = []
    metrics: list[Metric] = []
    tables: list[Table] = []
    charts: list[Chart] = []
    provenance: list[Provenance] = []
    no_data: bool = Field(default=False, description="The query was valid but nothing matched")


class Evidence(Model):
    id: str
    kind: Literal["tool_result", "optimization_result", "knowledge"]
    title: str
    summary: str
    tool: str
    arguments: dict[str, Any] = {}
    provenance: list[Provenance] = []
    passage: Passage | None = None


class Citation(Model):
    evidence_id: str
    document_id: str
    chunk_id: str
    title: str
    section: str
    source: str
    license: str
    excerpt: str
    similarity: float | None


class Statement(Model):
    """A finding or recommendation with the evidence that supports it."""

    text: str
    evidence_ids: list[str] = []


class ToolExecution(Model):
    tool: str
    arguments: dict[str, Any]
    status: Literal["ok", "no_data", "invalid_arguments", "error", "timeout", "rejected"]
    duration_ms: float
    evidence_ids: list[str] = []
    message: str | None = None


class NodeExecution(Model):
    node: str
    duration_ms: float
    detail: str | None = None


class TokenUsage(Model):
    input_tokens: int = 0
    output_tokens: int = 0
    llm_calls: int = 0


class ValidationIssue(Model):
    code: str
    severity: Literal["error", "warning"]
    message: str


class ValidationReport(Model):
    passed: bool
    checks: list[str]
    issues: list[ValidationIssue] = []
    repairs: int = 0


ReportType = Literal[
    "flight_performance",
    "route_performance",
    "airport_operations",
    "delay_analysis",
    "disruption_recovery",
    "optimization_comparison",
    "executive_summary",
]


class ReportSection(Model):
    title: str
    evidence_id: str
    tool: str
    summary: str
    findings: list[str]
    metrics: list[Metric]
    tables: list[Table]
    charts: list[Chart]


class AnalyticalReport(Model):
    report_id: str
    report_type: ReportType
    title: str
    scope: str
    generated_at: datetime
    generator: Literal["template"] = "template"
    key_findings: list[Statement]
    sections: list[ReportSection]
    recommendations: list[Statement]
    limitations: list[str]
    provenance: list[Provenance]
    references: list[Citation]


ResponseStatus = Literal[
    "complete", "partial", "insufficient_evidence", "clarification", "refused", "error"
]


class ExecutionMetadata(Model):
    trace_id: str
    mode: Mode
    provider: str | None = None
    model: str | None = None
    generator: Literal["template", "llm"]
    intent: Intent
    intent_source: Literal["rules", "llm"]
    status: ResponseStatus
    nodes: list[NodeExecution]
    duration_ms: float
    usage: TokenUsage | None = Field(default=None, description="Null when no LLM was called")
    validation: ValidationReport
    fallbacks: list[str] = []
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CopilotResponse(Model):
    session_id: str
    question: str
    answer: str = Field(description="Markdown. Evidence references look like [E1].")
    summary: str
    findings: list[Statement] = []
    metrics: list[Metric] = []
    recommendations: list[Statement] = []
    evidence: list[Evidence] = []
    citations: list[Citation] = []
    charts: list[Chart] = []
    tables: list[Table] = []
    limitations: list[str] = []
    executed_tools: list[ToolExecution] = []
    suggestions: list[str] = []
    report: AnalyticalReport | None = None
    execution_metadata: ExecutionMetadata
