"""Request and response schemas used only at the HTTP boundary."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import Field

from aviation_copilot.agent.service import Trace
from aviation_copilot.analytics.flights import GroupStats
from aviation_copilot.integrations.optimization import (
    MetricComparison,
    ScenarioDetail,
    Severity,
    SolverStats,
)
from aviation_copilot.retrieval.documents import Chunk, DocumentInfo
from aviation_copilot.schemas import DataKind, Mode, Model, ReportType, Scalar

SessionId = Field(None, pattern=r"^[0-9a-f]{32}$")


class ErrorResponse(Model):
    detail: str


class HealthResponse(Model):
    status: Literal["ok"] = "ok"
    version: str


class LimitsInfo(Model):
    max_question_chars: int
    max_tool_calls: int
    max_llm_calls: int
    max_graph_steps: int
    max_execution_seconds: float
    max_repair_attempts: int
    query_timeout_seconds: float


class RetrievalInfo(Model):
    embedding_model: str
    semantic_available: bool
    index: str
    top_k: int
    min_similarity: float
    documents: int
    chunks: int


class StatusResponse(Model):
    version: str
    mode: Mode
    provider: str | None
    model: str | None
    retrieval: RetrievalInfo
    limits: LimitsInfo
    optimization_source: str
    optimization_api_configured: bool
    ingestion_enabled: bool
    active_sessions: int


class ChatRequest(Model):
    question: str = Field(min_length=1, max_length=20_000)
    session_id: str | None = SessionId


class ToolInfo(Model):
    name: str
    category: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


class GraphNode(Model):
    name: str
    description: str


class GraphEdge(Model):
    source: str
    target: str
    label: str


class GraphInfo(Model):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    mermaid: str


class DatasetField(Model):
    name: str
    type: str


class DatasetInfo(Model):
    dataset_id: str
    name: str
    kind: DataKind
    source: str
    license: str
    coverage: str
    rows: int
    date_start: date | None = None
    date_end: date | None = None
    fields: list[DatasetField]
    not_available: list[str] = []
    notes: list[str] = []


class NamedCode(Model):
    code: str
    name: str


class AirportInfo(Model):
    code: str
    name: str
    city: str
    region: str
    latitude: float
    longitude: float


class FlightOverview(Model):
    """Aggregates for the data explorer, for the selected filter."""

    filter: dict[str, Any]
    overall: GroupStats
    by_month: list[GroupStats]
    by_airline: list[GroupStats]
    by_origin: list[GroupStats]
    airports: list[AirportInfo]
    airlines: list[NamedCode]


class RowsResponse(Model):
    rows: list[dict[str, Scalar]]
    total: int
    limit: int
    offset: int


class DocumentSummary(DocumentInfo):
    chunks: int
    words: int
    flagged_chunks: int


class DocumentDetail(Model):
    info: DocumentInfo
    chunks: list[Chunk]


class SearchRequest(Model):
    query: str = Field(min_length=2, max_length=500)
    top_k: int = Field(5, ge=1, le=10)
    category: str | None = Field(None, max_length=40)
    mode: Literal["hybrid", "semantic", "keyword"] = "hybrid"


class ScenarioSummary(Model):
    scenario_id: str
    family: str
    name: str
    severity: Severity
    disruptions: int
    status: str
    optimality_gap: float | None
    solve_seconds: float
    comparison: list[MetricComparison]


class ScenarioListResponse(Model):
    generated_at: str
    origin: str
    source: str
    license: str
    environment: dict[str, str]
    weights: dict[str, float]
    scenarios: list[ScenarioSummary]


class ScenarioResponse(Model):
    summary: ScenarioSummary
    baseline_stats: SolverStats
    optimized_stats: SolverStats
    baseline_valid: bool
    optimized_valid: bool | None
    detail: ScenarioDetail | None
    explanation: list[str]
    recommendations: list[str]
    limitations: list[str]


class LiveRunRequest(Model):
    confirm: bool = Field(False, description="Must be true: a run uses several CPU cores")


class ReportTemplateInfo(Model):
    report_type: ReportType
    title: str
    description: str


class TracesResponse(Model):
    traces: list[Trace]
