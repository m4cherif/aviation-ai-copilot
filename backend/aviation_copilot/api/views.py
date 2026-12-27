"""Read models shared by the API and the static demonstration export."""

from __future__ import annotations

from typing import Any

from aviation_copilot import __version__
from aviation_copilot.agent.graph import EDGES, NODES
from aviation_copilot.agent.service import Copilot
from aviation_copilot.analytics.flights import FlightFilter
from aviation_copilot.api.schemas import (
    AirportInfo,
    DatasetField,
    DatasetInfo,
    DocumentSummary,
    FlightOverview,
    GraphEdge,
    GraphInfo,
    GraphNode,
    LimitsInfo,
    NamedCode,
    ReportTemplateInfo,
    RetrievalInfo,
    ScenarioListResponse,
    ScenarioResponse,
    ScenarioSummary,
    StatusResponse,
    ToolInfo,
)
from aviation_copilot.integrations.optimization import SOURCE_URL, ScenarioResult
from aviation_copilot.reports.builder import TEMPLATES
from aviation_copilot.schemas import Provenance


def status(c: Copilot) -> StatusResponse:
    s = c.settings
    return StatusResponse(
        version=__version__,
        mode=c.mode,
        provider=c.provider.name if c.provider else None,
        model=c.provider.model if c.provider else None,
        retrieval=RetrievalInfo(
            embedding_model=c.knowledge.embedding_model,
            semantic_available=c.knowledge.semantic_available,
            index="FAISS IndexFlatIP (cosine) fused with BM25",
            top_k=s.retrieval_top_k,
            min_similarity=s.retrieval_min_similarity,
            documents=len(c.knowledge.documents),
            chunks=sum(len(d.chunks) for d in c.knowledge.documents),
        ),
        limits=LimitsInfo(**{k: getattr(s, k) for k in LimitsInfo.model_fields}),
        optimization_source=c.optimization.origin,
        optimization_api_configured=c.optimization_api is not None,
        ingestion_enabled=s.enable_ingestion,
        active_sessions=len(c.sessions),
    )


def tools(c: Copilot) -> list[ToolInfo]:
    return [
        ToolInfo(
            name=t.name,
            category=t.category,
            description=t.description,
            input_schema=t.input_schema(),
            output_schema=t.output_model.model_json_schema(),
        )
        for t in c.registry.tools
    ]


def graph(c: Copilot) -> GraphInfo:
    return GraphInfo(
        nodes=[GraphNode(name=n, description=d) for n, d in NODES],
        edges=[GraphEdge(source=s, target=t, label=label) for s, t, label in EDGES],
        mermaid=c.agent.graph.get_graph().draw_mermaid(),
    )


def datasets(c: Copilot) -> list[DatasetInfo]:
    def fields(table: str) -> list[DatasetField]:
        return [
            DatasetField(name=r["column_name"], type=r["column_type"])
            for r in c.database.query(f"DESCRIBE {table}")
        ]

    def base(p: Provenance) -> dict[str, Any]:
        return p.model_dump()

    metadata = c.database.metadata
    legs = c.database.query("SELECT count(*) AS n FROM schedule_flights")[0]["n"]
    return [
        DatasetInfo(
            **base(c.database.flight_provenance()),
            rows=metadata["rows"],
            date_start=metadata["date_start"],
            date_end=metadata["date_end"],
            fields=fields("flights"),
            not_available=[
                "aircraft type or tail number",
                "passengers",
                "crew",
                "fares",
                "weather",
            ],
            notes=[
                "Every flight of the reporting airlines between the ten airports; not a sample.",
                "Actual times are not stored; they follow from the schedule and the delay.",
                "Delays are actual minus scheduled minutes, with early flights negative.",
                "No endorsement by the US Department of Transportation is implied.",
            ],
        ),
        DatasetInfo(
            **base(c.database.schedule_provenance()),
            rows=legs,
            fields=fields("schedule_flights"),
            notes=[
                "Input of the optimization benchmark. All flights and passengers are generated."
            ],
        ),
        DatasetInfo(
            **base(c.optimization.provenance()),
            rows=len(c.optimization.entries),
            fields=[
                DatasetField(name=n, type="metric")
                for n in (m.metric for m in c.optimization.entries[0].comparison)
            ],
            notes=[
                "Imported from exported files; the optimization itself was not rerun.",
                "Costs are hypothetical units, not money.",
            ],
        ),
    ]


def overview(c: Copilot, f: FlightFilter) -> FlightOverview:
    return FlightOverview(
        filter=f.model_dump(mode="json", exclude_none=True),
        overall=c.flights.overall(f),
        by_month=c.flights.grouped(f, "month"),
        by_airline=c.flights.grouped(f, "airline"),
        by_origin=c.flights.grouped(f, "origin"),
        airports=[
            AirportInfo(code=code, **{k: v for k, v in a.items() if k != "airport"})
            for code, a in c.flights.airports.items()
        ],
        airlines=[NamedCode(code=k, name=v) for k, v in c.flights.airlines.items()],
    )


def documents(c: Copilot) -> list[DocumentSummary]:
    return [
        DocumentSummary(
            **d.info.model_dump(),
            chunks=len(d.chunks),
            words=d.word_count,
            flagged_chunks=sum(chunk.flagged for chunk in d.chunks),
        )
        for d in c.knowledge.documents
    ]


def _summary(e: ScenarioResult) -> ScenarioSummary:
    return ScenarioSummary(
        scenario_id=e.scenario_id,
        family=e.family,
        name=e.name,
        severity=e.severity,
        disruptions=e.disruptions,
        status=e.optimized_stats.status,
        optimality_gap=e.optimized_stats.optimality_gap,
        solve_seconds=e.optimized_stats.wall_time_seconds,
        comparison=list(e.comparison),
    )


def scenarios(c: Copilot) -> ScenarioListResponse:
    report = c.optimization.report
    return ScenarioListResponse(
        generated_at=report.generated_at,
        origin=c.optimization.origin,
        source=SOURCE_URL,
        license="MIT",
        environment=report.environment,
        weights={k: float(v) for k, v in report.config.get("weights", {}).items()},
        scenarios=[_summary(e) for e in report.entries],
    )


def scenario(c: Copilot, scenario_id: str) -> ScenarioResponse | None:
    entry = c.optimization.get(scenario_id)
    if entry is None:
        return None
    _, output = c.registry.execute("explain_optimization_tradeoffs", {"scenario_id": scenario_id})
    return ScenarioResponse(
        summary=_summary(entry),
        baseline_stats=entry.baseline_stats,
        optimized_stats=entry.optimized_stats,
        baseline_valid=entry.baseline_valid,
        optimized_valid=entry.optimized_valid,
        detail=c.optimization.detail(scenario_id),
        explanation=output.findings if output else [],
        recommendations=output.recommendations if output else [],
        limitations=output.limitations if output else [],
    )


def report_templates() -> list[ReportTemplateInfo]:
    return [
        ReportTemplateInfo(report_type=k, title=t.title, description=t.description)
        for k, t in TEMPLATES.items()
    ]
