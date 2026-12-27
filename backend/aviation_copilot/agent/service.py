"""Application service: wires all components and runs questions through the graph."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Iterator
from datetime import date
from typing import Any, cast

from langgraph.errors import GraphRecursionError

from aviation_copilot.agent.entities import Catalog
from aviation_copilot.agent.graph import AgentGraph, AgentState
from aviation_copilot.agent.templates import Draft
from aviation_copilot.analytics.database import AnalyticsDatabase
from aviation_copilot.analytics.flights import FlightAnalytics
from aviation_copilot.config import Settings
from aviation_copilot.evidence.validation import CHECKS, references
from aviation_copilot.integrations.optimization import OptimizationApiClient, OptimizationStore
from aviation_copilot.memory import SessionStore
from aviation_copilot.providers import LLMProvider, create_provider
from aviation_copilot.reports.builder import ReportOutput, register_report_tool
from aviation_copilot.retrieval.embeddings import Embedder, SentenceTransformerEmbedder
from aviation_copilot.retrieval.knowledge_base import KnowledgeBase
from aviation_copilot.schemas import (
    CopilotResponse,
    ExecutionMetadata,
    Intent,
    Mode,
    Model,
    NodeExecution,
    ResponseStatus,
    TokenUsage,
    ToolExecution,
    ValidationIssue,
    ValidationReport,
)
from aviation_copilot.tools.flight_tools import register_flight_tools
from aviation_copilot.tools.knowledge_tools import register_knowledge_tools
from aviation_copilot.tools.optimization_tools import register_optimization_tools
from aviation_copilot.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)
TRACE_LIMIT = 100


class Trace(Model):
    """Operational record of one request. Contains no question, answer or session id."""

    trace_id: str
    created_at: str
    mode: Mode
    intent: Intent
    status: ResponseStatus
    generator: str
    duration_ms: float
    nodes: list[NodeExecution]
    tools: list[dict[str, Any]]
    usage: TokenUsage | None
    fallbacks: int


class Copilot:
    def __init__(
        self,
        settings: Settings,
        *,
        provider: LLMProvider | None = None,
        embedder: Embedder | None = None,
    ):
        self.settings = settings
        samples = settings.data_dir / "samples"
        self.database = AnalyticsDatabase(
            samples,
            settings.cache_dir,
            threads=settings.duckdb_threads,
            timeout_seconds=settings.query_timeout_seconds,
        )
        self.flights = FlightAnalytics(self.database)
        self.optimization = OptimizationStore.load(
            samples / "optimization", settings.optimization_export_dir
        )
        self.optimization_api = (
            OptimizationApiClient(
                settings.optimization_api_url, settings.optimization_time_limit_seconds
            )
            if settings.optimization_api_url
            else None
        )
        self.knowledge = KnowledgeBase(
            embedder
            or SentenceTransformerEmbedder(settings.embedding_model, settings.embedding_threads),
            settings.data_dir / "knowledge",
            settings.cache_dir,
            settings.data_dir / "user_documents" if settings.enable_ingestion else None,
            min_similarity=settings.retrieval_min_similarity,
            max_user_documents=settings.max_user_documents,
        )
        self.registry = ToolRegistry()
        register_flight_tools(self.registry, self.flights)
        register_optimization_tools(self.registry, self.optimization)
        register_knowledge_tools(self.registry, self.knowledge)
        self.reports = register_report_tool(self.registry)
        self.provider = provider or create_provider(settings)
        metadata = self.database.metadata
        self.catalog = Catalog(
            airports=list(self.flights.airports),
            airlines=list(self.flights.airlines),
            start=date.fromisoformat(metadata["date_start"]),
            end=date.fromisoformat(metadata["date_end"]),
            optimization=self.optimization,
        )
        self.agent = AgentGraph(settings, self.registry, self.catalog, self.provider)
        self.sessions = SessionStore(settings.max_sessions, settings.session_ttl_seconds)
        self._traces: deque[Trace] = deque(maxlen=TRACE_LIMIT)
        self._trace_lock = threading.Lock()

    @property
    def mode(self) -> Mode:
        return Mode.LIVE if self.provider else Mode.OFFLINE

    def traces(self) -> list[Trace]:
        with self._trace_lock:
            return list(reversed(self._traces))

    def ask(self, question: str, session_id: str | None = None) -> CopilotResponse:
        for event, payload in self.stream(question, session_id):
            if event == "response":
                return cast(CopilotResponse, payload)
        raise RuntimeError("The workflow ended without a response")

    def stream(
        self, question: str, session_id: str | None = None
    ) -> Iterator[tuple[str, NodeExecution | CopilotResponse]]:
        """Yield ``("node", ...)`` for each finished graph node, then ``("response", ...)``."""
        started = time.perf_counter()
        session_id, context, lock = self.sessions.open(session_id)
        with lock:
            state = self.agent.initial_state(question, context)
            try:
                for mode, chunk in self.agent.graph.stream(
                    state,
                    {"recursion_limit": self.settings.max_graph_steps},
                    stream_mode=["updates", "values"],
                ):
                    if mode == "values":
                        state = cast(AgentState, chunk)
                    else:
                        for update in cast(dict[str, Any], chunk).values():
                            for node in update.get("nodes", []):
                                yield "node", node
            except GraphRecursionError:
                state["status"] = "error"
                state["draft"] = Draft(
                    "The analysis was stopped because it exceeded the step limit.", "Stopped."
                )
            response = self._response(state, session_id, started)
            if response.execution_metadata.status in ("complete", "partial"):
                context.remember(
                    state["question"],
                    response.answer,
                    state["decision"].entities,
                    self.agent.planned_calls(state),
                )
        yield "response", response

    def _response(self, state: AgentState, session_id: str, started: float) -> CopilotResponse:
        ledger, draft, status = state["ledger"], state["draft"], state["status"]
        decision = state["decision"]
        answered = status in ("complete", "partial")
        report = next(
            (o.report for o in ledger.outputs.values() if isinstance(o, ReportOutput)), None
        )
        used = references(draft.answer) | {
            i for s in [*draft.findings, *draft.recommendations] for i in s.evidence_ids
        }
        issues: list[ValidationIssue] = state["issues"]
        usage = state["usage"] if state["usage"].llm_calls else None
        duration = round((time.perf_counter() - started) * 1000, 1)
        metadata = ExecutionMetadata(
            trace_id=uuid.uuid4().hex,
            mode=self.mode,
            provider=self.provider.name if self.provider else None,
            model=self.provider.model if self.provider else None,
            generator="llm" if state["generator"] == "llm" else "template",
            intent=decision.intent,
            intent_source="llm" if state["intent_source"] == "llm" else "rules",
            status=status,
            nodes=state["nodes"],
            duration_ms=duration,
            usage=usage,
            validation=ValidationReport(
                passed=not any(i.severity == "error" for i in issues),
                checks=CHECKS if answered else [],
                issues=issues,
                repairs=min(state["repairs"], self.settings.max_repair_attempts),
            ),
            fallbacks=state["fallbacks"],
        )
        self._record(metadata, state["executions"])
        return CopilotResponse(
            session_id=session_id,
            question=state["question"],
            answer=draft.answer,
            summary=draft.summary,
            findings=draft.findings,
            metrics=ledger.metrics() if answered else [],
            recommendations=draft.recommendations,
            evidence=ledger.items,
            citations=ledger.citations(used),
            charts=ledger.charts() if answered else [],
            tables=ledger.tables() if answered else [],
            limitations=list(dict.fromkeys([*ledger.limitations, *draft.limitations]))
            if answered
            else [],
            executed_tools=state["executions"],
            suggestions=decision.options or (self._suggestions(state) if answered else []),
            report=report,
            execution_metadata=metadata,
        )

    @staticmethod
    def _suggestions(state: AgentState) -> list[str]:
        tools = {e.tool for e in state["executions"]}
        if tools & {"get_optimization_results", "explain_optimization_tradeoffs"}:
            return ["What about the severe scenario?", "What does a FEASIBLE CP-SAT result mean?"]
        if "compare_baseline_optimized" in tools or "list_optimization_scenarios" in tools:
            return [
                "Why did total delay increase while flight cancellations decreased?",
                "Generate an optimization comparison report",
            ]
        if "compare_airports" in tools:
            return ["What about Seattle?", "Which routes have the highest average departure delay?"]
        if tools & {"search_aviation_knowledge"}:
            return ["What are the main flight delay patterns in the available dataset?"]
        return ["What about Denver?", "Show the distribution of arrival delays"]

    def _record(self, metadata: ExecutionMetadata, executions: list[ToolExecution]) -> None:
        trace = Trace(
            trace_id=metadata.trace_id,
            created_at=metadata.created_at.isoformat(),
            mode=metadata.mode,
            intent=metadata.intent,
            status=metadata.status,
            generator=metadata.generator,
            duration_ms=metadata.duration_ms,
            nodes=metadata.nodes,
            tools=[
                {"tool": e.tool, "status": e.status, "duration_ms": e.duration_ms}
                for e in executions
            ],
            usage=metadata.usage,
            fallbacks=len(metadata.fallbacks),
        )
        with self._trace_lock:
            self._traces.append(trace)
        logger.info(
            "trace=%s intent=%s status=%s duration_ms=%.0f",
            metadata.trace_id,
            metadata.intent,
            metadata.status,
            metadata.duration_ms,
        )
