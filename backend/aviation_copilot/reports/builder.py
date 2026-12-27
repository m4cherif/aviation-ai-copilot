"""Reports assembled from real tool results by fixed templates."""

from __future__ import annotations

import csv
import io
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from pydantic import Field, model_validator

from aviation_copilot.schemas import (
    AnalyticalReport,
    Citation,
    Model,
    ReportSection,
    ReportType,
    Scalar,
    Statement,
    Table,
    ToolOutput,
)
from aviation_copilot.tools.knowledge_tools import KnowledgeOutput
from aviation_copilot.tools.registry import Tool, ToolInputError, ToolRegistry


class ReportInput(Model):
    report_type: ReportType
    airports: list[str] = Field([], max_length=10, description="IATA codes to focus on")
    airline: str | None = Field(None, description="Airline code")
    origin: str | None = None
    destination: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    scenario_id: str | None = Field(None, pattern=r"^[a-z0-9_]{1,64}$")

    @model_validator(mode="after")
    def _dates(self) -> ReportInput:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date is after end_date")
        return self

    def period(self) -> dict[str, Any]:
        values = {"start_date": self.start_date, "end_date": self.end_date, "airline": self.airline}
        return {k: str(v) for k, v in values.items() if v is not None}

    def flights(self) -> dict[str, Any]:
        route = {"origin": self.origin, "destination": self.destination}
        filters = self.period() | {k: v for k, v in route.items() if v}
        if len(self.airports) == 1 and not (self.origin or self.destination):
            filters["airport"] = self.airports[0]
        return filters


Step = tuple[str, str, dict[str, Any]]
"""Section title, tool name and arguments."""


@dataclass(frozen=True)
class Template:
    title: str
    description: str
    steps: Callable[[ReportInput], list[Step]]
    knowledge: str


def _airport_steps(q: ReportInput) -> list[Step]:
    steps: list[Step] = []
    if len(q.airports) > 1:
        steps.append(("Comparison", "compare_airports", {"airports": q.airports, **q.period()}))
    base = q.flights()
    return [
        *steps,
        ("Departure delays by origin", "analyze_departure_delays", {**base, "group_by": "origin"}),
        (
            "Arrival delays by destination",
            "analyze_arrival_delays",
            {**base, "group_by": "destination"},
        ),
        ("Delays by hour", "analyze_departure_delays", {**base, "group_by": "hour"}),
    ]


def _recovery_steps(q: ReportInput) -> list[Step]:
    if q.scenario_id:
        s = {"scenario_id": q.scenario_id}
        return [
            ("Results", "get_optimization_results", s),
            ("Trade-offs", "explain_optimization_tradeoffs", s),
        ]
    metrics = ("cancelled_flights", "total_delay_minutes", "on_time_rate")
    titles = ("Cancellations", "Total delay", "On-time rate")
    return [
        (t, "compare_baseline_optimized", {"metric": m})
        for t, m in zip(titles, metrics, strict=True)
    ]


TEMPLATES: dict[ReportType, Template] = {
    "flight_performance": Template(
        "Flight Performance Report",
        "Volume, punctuality, cancellations and monthly trends.",
        lambda q: [
            ("Overall performance", "get_flight_summary", q.flights()),
            ("Monthly trends", "get_operational_trends", q.flights()),
            ("Cancellations", "get_cancellation_statistics", q.flights()),
        ],
        "punctuality indicators and cancellation rate",
    ),
    "route_performance": Template(
        "Route Performance Report",
        "Ranking of routes, or details of one route.",
        lambda q: (
            [
                ("Departure delay", "analyze_route_performance", q.flights()),
                (
                    "Arrival punctuality",
                    "analyze_route_performance",
                    {**q.flights(), "sort_by": "late_arr_pct"},
                ),
            ]
            if not (q.origin and q.destination)
            else [
                ("Route statistics", "analyze_route_performance", q.flights()),
                ("Arrival delay distribution", "get_delay_distribution", q.flights()),
                ("Monthly trends", "get_operational_trends", q.flights()),
            ]
        ),
        "fair comparison between routes, sample size",
    ),
    "airport_operations": Template(
        "Airport Operations Report",
        "Departure and arrival delays by airport and hour.",
        _airport_steps,
        "delay propagation at hubs",
    ),
    "delay_analysis": Template(
        "Delay Analysis Report",
        "Distribution, timing and reported causes of delay.",
        lambda q: [
            ("Distribution", "get_delay_distribution", q.flights()),
            ("Delays by hour", "analyze_departure_delays", {**q.flights(), "group_by": "hour"}),
            ("Monthly pattern", "analyze_arrival_delays", {**q.flights(), "group_by": "month"}),
            ("Reported causes", "analyze_delay_causes", q.flights()),
        ],
        "reported causes of delay and late-arriving aircraft",
    ),
    "disruption_recovery": Template(
        "Disruption Recovery Report",
        "Recovery results by scenario, or one scenario in detail.",
        _recovery_steps,
        "disruption recovery actions, delay or cancel",
    ),
    "optimization_comparison": Template(
        "Optimization Comparison Report",
        "Baseline and optimized cost, solver status and trade-offs.",
        lambda q: [
            ("Scenarios", "list_optimization_scenarios", {}),
            ("Hypothetical cost", "compare_baseline_optimized", {"metric": "operational_cost"}),
            ("Cancellations", "compare_baseline_optimized", {"metric": "cancelled_flights"}),
        ],
        "interpreting optimization results, feasible and optimal status",
    ),
    "executive_summary": Template(
        "Executive Summary",
        "Key figures from flight data and optimization results.",
        lambda q: [
            ("Flight performance", "get_flight_summary", q.flights()),
            ("Causes of delay", "analyze_delay_causes", q.flights()),
            ("Optimization results", "compare_baseline_optimized", {"metric": "operational_cost"}),
        ],
        "limitations before applying results to real operations",
    ),
}


class ReportOutput(ToolOutput):
    report: AnalyticalReport | None = None


def _scope(q: ReportInput, outputs: list[ToolOutput]) -> str:
    parts = []
    if q.origin or q.destination:
        parts.append(f"route {q.origin or 'any'}-{q.destination or 'any'}")
    if q.airports:
        parts.append("airports " + ", ".join(q.airports))
    if q.airline:
        parts.append(f"airline {q.airline}")
    if q.start_date or q.end_date:
        parts.append(f"{q.start_date or 'start'} to {q.end_date or 'end'}")
    if q.scenario_id:
        parts.append(f"scenario {q.scenario_id}")
    coverage = "; ".join(dict.fromkeys(p.coverage for o in outputs for p in o.provenance))
    return f"{', '.join(parts) or 'All available data'}. Data coverage: {coverage}."


class ReportBuilder:
    def __init__(self, registry: ToolRegistry):
        self._registry = registry

    def build(self, q: ReportInput) -> AnalyticalReport:
        template = TEMPLATES[q.report_type]
        sections: list[ReportSection] = []
        outputs: list[ToolOutput] = []
        findings: list[Statement] = []
        recommendations: list[Statement] = []
        limitations: list[str] = []
        for title, tool, arguments in template.steps(q):
            execution, output = self._registry.execute(tool, arguments)
            if output is None:
                if execution.status == "invalid_arguments":
                    raise ToolInputError(execution.message or "Invalid report parameters")
                limitations.append(f"Section '{title}' is missing: {execution.message}")
                continue
            if output.no_data:
                limitations.append(f"Section '{title}' is empty: {output.summary}")
                continue
            evidence_id = f"R{len(sections) + 1}"
            outputs.append(output)
            sections.append(
                ReportSection(
                    title=title,
                    evidence_id=evidence_id,
                    tool=tool,
                    summary=output.summary,
                    findings=output.findings,
                    metrics=[
                        m.model_copy(update={"evidence_id": evidence_id}) for m in output.metrics
                    ],
                    tables=[
                        t.model_copy(
                            update={"evidence_id": evidence_id, "id": f"{evidence_id}-{t.id}"}
                        )
                        for t in output.tables
                    ],
                    charts=[
                        c.model_copy(
                            update={"evidence_id": evidence_id, "id": f"{evidence_id}-{c.id}"}
                        )
                        for c in output.charts
                    ],
                )
            )
            findings += [Statement(text=t, evidence_ids=[evidence_id]) for t in output.findings[:2]]
            recommendations += [
                Statement(text=t, evidence_ids=[evidence_id]) for t in output.recommendations
            ]
            limitations += output.limitations
        if not sections:
            raise ToolInputError("No data matches the requested report scope")
        references: list[Citation] = []
        _, found = self._registry.execute(
            "search_aviation_knowledge", {"query": template.knowledge, "top_k": 3}
        )
        if isinstance(found, KnowledgeOutput):
            references = [
                Citation(
                    evidence_id=f"K{i}",
                    document_id=p.document_id,
                    chunk_id=p.chunk_id,
                    title=p.title,
                    section=p.section,
                    source=p.source,
                    license=p.license,
                    excerpt=p.text[:400],
                    similarity=p.similarity,
                )
                for i, p in enumerate(found.passages, start=1)
            ]
        limitations.append(
            "Assembled automatically from predefined analyses. For analytical use only, not for "
            "operational decisions."
        )
        return AnalyticalReport(
            report_id=uuid.uuid4().hex,
            report_type=q.report_type,
            title=template.title,
            scope=_scope(q, outputs),
            generated_at=datetime.now(UTC),
            key_findings=findings,
            sections=sections,
            recommendations=recommendations,
            limitations=list(dict.fromkeys(limitations)),
            provenance=list({p.dataset_id: p for o in outputs for p in o.provenance}.values()),
            references=references,
        )


def register_report_tool(registry: ToolRegistry) -> ReportBuilder:
    builder = ReportBuilder(registry)

    def handler(q: ReportInput) -> ReportOutput:
        report = builder.build(q)
        return ReportOutput(
            summary=f"{report.title} with {len(report.sections)} sections.",
            findings=[s.text for s in report.key_findings],
            recommendations=[s.text for s in report.recommendations],
            limitations=report.limitations,
            metrics=[m for s in report.sections[:2] for m in s.metrics][:6],
            provenance=report.provenance,
            report=report,
        )

    kinds = "; ".join(f"{k}: {t.description}" for k, t in TEMPLATES.items())
    registry.register(
        Tool(
            "generate_analytical_report",
            f"Generate a complete structured report. Use only when a report is requested. {kinds}",
            "reports",
            ReportInput,
            ReportOutput,
            handler,
        )
    )
    return builder


def _cell(value: Scalar) -> str:
    if value is None:
        return "–"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int | float):
        return f"{value:,}"
    return re.sub(r"([|\\<>])", r"\\\1", value.replace("\n", " "))


def table_markdown(table: Table) -> str:
    heads = [c.label + (f" ({c.unit})" if c.unit else "") for c in table.columns]
    lines = [
        "| " + " | ".join(heads) + " |",
        "|" + "|".join("---:" if c.numeric else "---" for c in table.columns) + "|",
    ]
    lines += [
        "| " + " | ".join(_cell(row.get(c.key)) for c in table.columns) + " |" for row in table.rows
    ]
    return "\n".join(lines)


def report_markdown(report: AnalyticalReport) -> str:
    out = [
        f"# {report.title}",
        f"Generated {report.generated_at:%Y-%m-%d %H:%M} UTC by Aviation AI Copilot (template, "
        "no language model).",
        f"**Scope:** {report.scope}",
        "## Key findings",
        "\n".join(f"- {s.text} [{', '.join(s.evidence_ids)}]" for s in report.key_findings),
    ]
    for section in report.sections:
        out += [f"## {section.title} [{section.evidence_id}]", section.summary]
        if section.metrics:
            out.append(
                "\n".join(
                    f"- **{m.label}:** {_cell(m.value)}{' ' + m.unit if m.unit else ''}"
                    for m in section.metrics
                )
            )
        if section.findings:
            out.append("\n".join(f"- {f}" for f in section.findings))
        for table in section.tables:
            out += [f"**{table.title}**", table_markdown(table)]
            if table.note:
                out.append(f"*{table.note}*")
    if report.recommendations:
        out += [
            "## Recommendations (advisory)",
            "\n".join(f"- {s.text} [{', '.join(s.evidence_ids)}]" for s in report.recommendations),
        ]
    out += ["## Limitations", "\n".join(f"- {item}" for item in report.limitations)]
    out += [
        "## Data provenance",
        "\n".join(
            f"- **{p.name}** ({p.kind.replace('_', ' ')}): {p.source}. {p.coverage}. "
            f"Licence: {p.license}."
            for p in report.provenance
        ),
    ]
    if report.references:
        out += [
            "## References",
            "\n".join(
                f"- [{r.evidence_id}] {r.title}, section “{r.section}” ({r.chunk_id}). {r.source}"
                for r in report.references
            ),
        ]
    return "\n\n".join(out) + "\n"


def table_csv(table: Table) -> str:
    """CSV export. Text cells that a spreadsheet could run as a formula are neutralised."""

    def safe(value: Scalar) -> Scalar:
        if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
            return "'" + value
        return value

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([c.key for c in table.columns])
    writer.writerows([safe(row.get(c.key)) for c in table.columns] for row in table.rows)
    return buffer.getvalue()
