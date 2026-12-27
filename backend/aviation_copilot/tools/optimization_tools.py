"""Tools that interpret imported optimization results. None of them runs a solver."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from aviation_copilot.integrations.optimization import (
    SEVERITY_ORDER,
    MetricComparison,
    OptimizationStore,
    ScenarioResult,
    Severity,
)
from aviation_copilot.schemas import Chart, Column, Metric, Model, Scalar, Series, Table, ToolOutput
from aviation_copilot.tools.registry import Tool, ToolInputError, ToolRegistry

COST_NOTE = (
    "Costs are hypothetical units from the model's objective, not money. They are not savings."
)
SYNTHETIC_NOTE = (
    "Schedule, fleet and disruptions are synthetic. The baseline is a simple rule set, not an "
    "airline procedure, so improvements do not transfer to real operations."
)
STATUS_MEANING = {
    "OPTIMAL": "proven optimal for this model, input and set of weights",
    "FEASIBLE": "a valid schedule, but not proven optimal",
    "INFEASIBLE": "proven that no schedule satisfies the constraints",
    "UNKNOWN": "no schedule and no proof within the time limit",
    "MODEL_INVALID": "the solver rejected the model",
}
COST_LABELS = {
    "cancellation": "Cancellations",
    "passenger_delay": "Passenger delay",
    "delay": "Flight delay",
    "aircraft_reassignment": "Aircraft changes",
    "gate_reassignment": "Gate changes",
}
METRIC_CHOICES = Literal[
    "operational_cost",
    "cancelled_flights",
    "cancelled_passengers",
    "total_delay_minutes",
    "passenger_delay_minutes",
    "average_delay",
    "on_time_rate",
    "aircraft_reassignments",
    "gate_reassignments",
]


def show(value: float | None, unit: str) -> str:
    if value is None:
        return "not available"
    if unit == "ratio":
        return f"{100 * value:.1f}%"
    text = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.1f}"
    return f"{text} {unit}"


def percent(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(100 * value, digits)


def in_unit(value: float | None, unit: str) -> float | None:
    """Ratios are presented as percentages, everything else unchanged."""
    if unit == "ratio":
        return percent(value)
    return None if value is None else round(value, 2)


def status_sentence(e: ScenarioResult) -> str:
    s = e.optimized_stats
    text = f"Solver status {s.status}: {STATUS_MEANING[s.status]}."
    if s.status == "FEASIBLE" and s.optimality_gap is not None:
        text += (
            f" The remaining gap to the lower bound is {100 * s.optimality_gap:.1f}% after "
            f"{s.wall_time_seconds:.1f} s; a cheaper schedule may exist."
        )
    return text


class NoInput(Model):
    pass


class ScenarioInput(Model):
    scenario_id: str = Field(
        pattern=r"^[a-z0-9_]{1,64}$", description="Scenario id, e.g. 'combined_moderate'"
    )


class CompareInput(Model):
    scenario_ids: list[str] = Field([], max_length=16, description="Empty means all scenarios")
    family: str | None = Field(None, max_length=64, description="Restrict to a disruption family")
    severity: Severity | None = None
    metric: METRIC_CHOICES = Field("operational_cost", description="Metric used for the ranking")


class ScenarioOverview(Model):
    scenario_id: str
    family: str
    severity: Severity
    status: str


class ScenarioListOutput(ToolOutput):
    scenarios: list[ScenarioOverview]


class ScenarioOutput(ToolOutput):
    scenario_id: str
    status: str
    optimality_gap: float | None


class ScenarioChange(Model):
    scenario_id: str
    baseline: float | None
    optimized: float | None
    difference: float | None
    improvement_percent: float | None


class ComparisonOutput(ToolOutput):
    metric: str
    changes: list[ScenarioChange]


class TradeoffOutput(ToolOutput):
    scenario_id: str
    cost_change: dict[str, float]
    improved: list[str]
    worsened: list[str]


class OptimizationTools:
    def __init__(self, store: OptimizationStore):
        self.store = store
        self.provenance = store.provenance()

    def _get(self, scenario_id: str) -> ScenarioResult:
        entry = self.store.get(scenario_id)
        if entry is None:
            known = ", ".join(e.scenario_id for e in self.store.entries)
            raise ToolInputError(f"Unknown scenario '{scenario_id}'. Available: {known}")
        return entry

    # list_optimization_scenarios
    def list(self, _: NoInput) -> ScenarioListOutput:
        entries = self.store.entries
        optimal = sum(e.optimized_stats.status == "OPTIMAL" for e in entries)
        feasible = sum(e.optimized_stats.status == "FEASIBLE" for e in entries)
        rows: list[dict[str, Scalar]] = [
            {
                "scenario_id": e.scenario_id,
                "name": e.name,
                "severity": e.severity,
                "disruptions": e.disruptions,
                "status": e.optimized_stats.status,
                "gap_pct": percent(e.optimized_stats.optimality_gap),
            }
            for e in entries
        ]
        return ScenarioListOutput(
            summary=f"{len(entries)} benchmark scenarios are available.",
            findings=[
                f"{optimal} scenarios were solved to proven optimality and {feasible} ended "
                "FEASIBLE at the time limit, without an optimality proof.",
                "Disruption families: "
                + ", ".join(f.replace("_", " ") for f in self.store.families)
                + ".",
            ],
            metrics=[
                Metric(key="scenarios", label="Scenarios", value=len(entries), unit=""),
                Metric(key="optimal", label="Proven optimal", value=optimal, unit=""),
                Metric(key="feasible", label="Feasible, not proven", value=feasible, unit=""),
            ],
            tables=[
                Table(
                    id="scenarios",
                    title="Benchmark scenarios",
                    columns=[
                        Column(key="scenario_id", label="Scenario"),
                        Column(key="name", label="Disruption"),
                        Column(key="severity", label="Severity"),
                        Column(key="disruptions", label="Events", numeric=True),
                        Column(key="status", label="Solver status"),
                        Column(key="gap_pct", label="Gap", unit="%", numeric=True),
                    ],
                    rows=rows,
                )
            ],
            limitations=[SYNTHETIC_NOTE],
            provenance=[self.provenance],
            scenarios=[
                ScenarioOverview(
                    scenario_id=e.scenario_id,
                    family=e.family,
                    severity=e.severity,
                    status=e.optimized_stats.status,
                )
                for e in entries
            ],
        )

    def _comparison_table(self, e: ScenarioResult) -> Table:
        rows: list[dict[str, Scalar]] = []
        for m in e.comparison:
            unit = "%" if m.unit == "ratio" else m.unit
            effect = "no preference"
            if m.higher_is_better is not None and m.difference is not None:
                better = (m.difference > 0) == m.higher_is_better
                effect = (
                    "unchanged" if abs(m.difference) < 1e-9 else "better" if better else "worse"
                )
            rows.append(
                {
                    "metric": m.label,
                    "unit": unit,
                    "baseline": in_unit(m.baseline, m.unit),
                    "optimized": in_unit(m.optimized, m.unit),
                    "difference": in_unit(m.difference, m.unit),
                    "effect": effect,
                }
            )
        return Table(
            id="comparison",
            title=f"Baseline and optimized schedule: {e.title}",
            columns=[
                Column(key="metric", label="Metric"),
                Column(key="unit", label="Unit"),
                Column(key="baseline", label="Baseline", numeric=True),
                Column(key="optimized", label="Optimized", numeric=True),
                Column(key="difference", label="Difference", numeric=True),
                Column(key="effect", label="Effect"),
            ],
            rows=rows,
        )

    @staticmethod
    def _change(m: MetricComparison) -> str:
        return f"{m.label}: {show(m.baseline, m.unit)} to {show(m.optimized, m.unit)}"

    # get_optimization_results
    def results(self, q: ScenarioInput) -> ScenarioOutput:
        e = self._get(q.scenario_id)
        detail = self.store.detail(e.scenario_id)
        cost, cancelled = e.metric("operational_cost"), e.metric("cancelled_flights")
        delay, on_time = e.metric("total_delay_minutes"), e.metric("on_time_rate")
        stats = e.optimized_stats
        findings = [
            status_sentence(e),
            self._change(cost)
            + (
                f" ({cost.improvement_percent:+.1f}% improvement)."
                if cost.improvement_percent is not None
                else "."
            ),
            f"{self._change(cancelled)}. {self._change(delay)}. {self._change(on_time)}.",
        ]
        tables = [self._comparison_table(e)]
        if detail and detail.changes:
            legs = (e.metric("operated_flights").optimized or 0) + (cancelled.optimized or 0)
            changed_aircraft = sum(
                c.assigned_aircraft not in (None, c.planned_aircraft) for c in detail.changes
            )
            changed_gate = sum(
                c.assigned_gate not in (None, c.planned_gate) for c in detail.changes
            )
            findings.append(
                f"{len(detail.changes)} of {legs:.0f} legs differ from the published schedule: "
                f"{changed_aircraft} legs use another aircraft, {changed_gate} another gate, "
                f"{sum(c.cancelled for c in detail.changes)} are cancelled."
            )
            ordered = sorted(detail.changes, key=lambda c: (not c.cancelled, -(c.delay_min or 0)))
            tables.append(
                Table(
                    id="changes",
                    title="Largest schedule changes in the optimized plan",
                    columns=[
                        Column(key="flight", label="Leg"),
                        Column(key="route", label="Route"),
                        Column(key="passengers", label="Passengers", numeric=True),
                        Column(key="outcome", label="Outcome"),
                        Column(key="delay", label="Delay", unit="min", numeric=True),
                        Column(key="aircraft", label="Aircraft"),
                        Column(key="gate", label="Gate"),
                    ],
                    rows=[
                        {
                            "flight": c.flight_id,
                            "route": c.route,
                            "passengers": c.passengers,
                            "outcome": "Cancelled" if c.cancelled else "Operated",
                            "delay": c.delay_min,
                            "aircraft": c.planned_aircraft
                            if c.assigned_aircraft in (None, c.planned_aircraft)
                            else f"{c.planned_aircraft} → {c.assigned_aircraft}",
                            "gate": c.planned_gate
                            if c.assigned_gate in (None, c.planned_gate)
                            else f"{c.planned_gate} → {c.assigned_gate}",
                        }
                        for c in ordered[:12]
                    ],
                    note=f"12 of {len(ordered)} changed legs" if len(ordered) > 12 else None,
                )
            )
        valid = "passed" if e.optimized_valid else "did not pass"
        findings.append(f"The optimized schedule {valid} the project's independent validator.")
        return ScenarioOutput(
            summary=f"{e.title}: baseline and optimized recovery results.",
            findings=findings,
            metrics=[
                Metric(
                    key="baseline_cost",
                    label="Baseline cost",
                    value=in_unit(cost.baseline, cost.unit),
                    unit="cost units",
                    note="Hypothetical, not money",
                ),
                Metric(
                    key="optimized_cost",
                    label="Optimized cost",
                    value=in_unit(cost.optimized, cost.unit),
                    unit="cost units",
                    note="Hypothetical, not money",
                ),
                Metric(
                    key="cancelled_baseline",
                    label="Cancelled, baseline",
                    value=cancelled.baseline,
                    unit="flights",
                ),
                Metric(
                    key="cancelled_optimized",
                    label="Cancelled, optimized",
                    value=cancelled.optimized,
                    unit="flights",
                ),
                Metric(
                    key="gap",
                    label="Optimality gap",
                    value=percent(stats.optimality_gap),
                    unit="%",
                    note=stats.status,
                ),
                Metric(
                    key="solve_time",
                    label="Solver time",
                    value=round(stats.wall_time_seconds, 1),
                    unit="s",
                ),
            ],
            tables=tables,
            limitations=[COST_NOTE, SYNTHETIC_NOTE],
            provenance=[self.provenance],
            scenario_id=e.scenario_id,
            status=stats.status,
            optimality_gap=stats.optimality_gap,
        )

    # compare_baseline_optimized
    def compare(self, q: CompareInput) -> ComparisonOutput:
        entries = [self._get(i) for i in q.scenario_ids] or list(self.store.entries)
        if q.family is not None:
            if q.family not in self.store.families:
                raise ToolInputError(f"Unknown family. Available: {', '.join(self.store.families)}")
            entries = [e for e in entries if e.family == q.family]
        if q.severity is not None:
            entries = [e for e in entries if e.severity == q.severity]
        if not entries:
            return ComparisonOutput(
                summary="No scenario matches this selection.",
                provenance=[self.provenance],
                no_data=True,
                metric=q.metric,
                changes=[],
            )
        entries.sort(key=lambda e: (e.family, SEVERITY_ORDER[e.severity]))
        items = [(e, e.metric(q.metric)) for e in entries]
        first = items[0][1]
        label, unit = first.label.lower(), "%" if first.unit == "ratio" else first.unit
        gains = [
            (e, m, m.difference if m.higher_is_better else -m.difference)
            for e, m in items
            if m.difference is not None
        ]
        findings = []
        if gains:
            best = max(gains, key=lambda g: g[2])
            if best[2] > 0:
                e, m, _ = best
                findings.append(
                    f"Largest absolute improvement in {label}: {e.scenario_id}, from "
                    f"{show(m.baseline, m.unit)} to {show(m.optimized, m.unit)}, a change of "
                    f"{show(abs(m.difference or 0), m.unit)}. Its solver status is "
                    f"{e.optimized_stats.status}."
                )
            relative = [g for g in gains if g[1].improvement_percent]
            if len(relative) > 1:
                e, m, _ = max(relative, key=lambda g: g[1].improvement_percent or 0)
                findings.append(
                    f"Largest relative improvement: {e.scenario_id} with "
                    f"{m.improvement_percent:.1f}%."
                )
            worse = [e.scenario_id for e, _, gain in gains if gain < -1e-9]
            same = sum(abs(gain) <= 1e-9 for _, _, gain in gains)
            if worse:
                findings.append(
                    f"The optimized schedule is worse than the baseline on this metric in: "
                    f"{', '.join(worse)}."
                )
            if same:
                findings.append(f"No change in {same} of {len(gains)} scenarios.")
        open_ids = [e.scenario_id for e in entries if e.optimized_stats.status == "FEASIBLE"]
        limits = [SYNTHETIC_NOTE]
        if q.metric == "operational_cost":
            limits.insert(0, COST_NOTE)
        if open_ids:
            limits.append(
                f"FEASIBLE, not proven optimal: {', '.join(open_ids)}. A FEASIBLE result carries no "
                "guarantee of improving on the baseline."
            )
        rows: list[dict[str, Scalar]] = [
            {
                "scenario": e.scenario_id,
                "severity": e.severity,
                "status": e.optimized_stats.status,
                "gap_pct": percent(e.optimized_stats.optimality_gap),
                "baseline": in_unit(m.baseline, m.unit),
                "optimized": in_unit(m.optimized, m.unit),
                "difference": in_unit(m.difference, m.unit),
                "improvement_pct": None
                if m.improvement_percent is None
                else round(m.improvement_percent, 1),
                "cancelled": f"{e.metric('cancelled_flights').baseline:.0f} → "
                f"{e.metric('cancelled_flights').optimized:.0f}",
            }
            for e, m in items
        ]
        return ComparisonOutput(
            summary=f"{first.label}, baseline and optimized, for {len(entries)} scenario(s).",
            findings=findings,
            metrics=[
                Metric(
                    key=f"best_{q.metric}",
                    label=f"{best[0].scenario_id}: change in {label}",
                    value=in_unit(best[1].difference, best[1].unit),
                    unit="percentage points" if unit == "%" else unit,
                )
            ]
            if gains and best[2] > 0
            else [],
            tables=[
                Table(
                    id="scenario_comparison",
                    title=f"{first.label} by scenario",
                    columns=[
                        Column(key="scenario", label="Scenario"),
                        Column(key="severity", label="Severity"),
                        Column(key="status", label="Solver status"),
                        Column(key="gap_pct", label="Gap", unit="%", numeric=True),
                        Column(key="baseline", label="Baseline", unit=unit, numeric=True),
                        Column(key="optimized", label="Optimized", unit=unit, numeric=True),
                        Column(key="difference", label="Difference", numeric=True),
                        Column(key="improvement_pct", label="Improvement", unit="%", numeric=True),
                        Column(key="cancelled", label="Cancelled flights"),
                    ],
                    rows=rows,
                    note="Improvement is signed so that positive is better",
                )
            ],
            charts=[
                Chart(
                    id="scenario_comparison",
                    title=f"{first.label}: baseline and optimized",
                    kind="bar",
                    x_key="scenario",
                    series=[
                        Series(key="baseline", label="Baseline"),
                        Series(key="optimized", label="Optimized"),
                    ],
                    unit=unit,
                    data=[{k: r[k] for k in ("scenario", "baseline", "optimized")} for r in rows],
                    horizontal=True,
                )
            ],
            limitations=limits,
            provenance=[self.provenance],
            metric=q.metric,
            changes=[
                ScenarioChange(
                    scenario_id=e.scenario_id,
                    baseline=m.baseline,
                    optimized=m.optimized,
                    difference=m.difference,
                    improvement_percent=m.improvement_percent,
                )
                for e, m in items
            ],
        )

    # explain_optimization_tradeoffs
    def tradeoffs(self, q: ScenarioInput) -> TradeoffOutput:
        e = self._get(q.scenario_id)
        detail = self.store.detail(e.scenario_id)
        improved: list[MetricComparison] = []
        worsened: list[MetricComparison] = []
        for m in e.comparison:
            if m.higher_is_better is None or not m.difference or abs(m.difference) < 1e-9:
                continue
            (improved if (m.difference > 0) == m.higher_is_better else worsened).append(m)
        findings = []
        cancelled, delay = e.metric("cancelled_flights"), e.metric("total_delay_minutes")
        weights = self.store.report.config.get("weights", {})
        change: dict[str, float] = {}
        tables: list[Table] = []
        charts: list[Chart] = []
        if detail and detail.optimized_cost:
            before, after = detail.baseline_cost, detail.optimized_cost
            change = {k: round(getattr(after, k) - getattr(before, k), 1) for k in COST_LABELS}
            rows: list[dict[str, Scalar]] = [
                {
                    "component": label,
                    "baseline": round(getattr(before, k), 1),
                    "optimized": round(getattr(after, k), 1),
                    "difference": change[k],
                }
                for k, label in COST_LABELS.items()
            ]
            tables.append(
                Table(
                    id="cost_components",
                    title="Objective components (hypothetical cost units)",
                    columns=[
                        Column(key="component", label="Component"),
                        Column(key="baseline", label="Baseline", numeric=True),
                        Column(key="optimized", label="Optimized", numeric=True),
                        Column(key="difference", label="Difference", numeric=True),
                    ],
                    rows=rows,
                )
            )
            charts.append(
                Chart(
                    id="cost_components",
                    title="Objective components, baseline and optimized",
                    kind="bar",
                    x_key="component",
                    series=[
                        Series(key="baseline", label="Baseline"),
                        Series(key="optimized", label="Optimized"),
                    ],
                    unit="cost units",
                    data=[{k: r[k] for k in ("component", "baseline", "optimized")} for r in rows],
                    horizontal=True,
                )
            )
            total = after.total - before.total
            key = max(change, key=lambda k: abs(change[k]))
            if abs(total) < 0.05:
                findings.append(
                    f"The total cost is unchanged at {after.total:,.1f} cost units; the optimizer "
                    "found no cheaper schedule."
                )
            else:
                findings.append(
                    f"Total cost changes by {total:+,.1f} cost units. The largest contribution is "
                    f"{COST_LABELS[key].lower()} with {change[key]:+,.1f}."
                )
        if (cancelled.difference or 0) < 0 and (delay.difference or 0) > 0:
            findings.append(
                f"Total delay rises from {show(delay.baseline, 'min')} to "
                f"{show(delay.optimized, 'min')} while cancellations fall from "
                f"{show(cancelled.baseline, 'flights')} to {show(cancelled.optimized, 'flights')}. "
                "A cancelled flight adds no delay minutes, so operating it again, even late, "
                "increases total delay."
            )
            if weights:
                findings.append(
                    f"The objective prefers this: cancelling a lowest-priority leg costs "
                    f"{weights['cancelled_flight']:,.0f} units plus "
                    f"{weights['cancelled_passenger']:g} per passenger, a minute of delay "
                    f"{weights['delay_minute']:g} plus {weights['passenger_delay_minute']:g} per "
                    "passenger."
                )
        elif (cancelled.difference or 0) == 0 and (delay.difference or 0) > 0:
            findings.append(
                f"Cancellations are unchanged at {show(cancelled.optimized, 'flights')}, but total "
                f"delay rises from {show(delay.baseline, 'min')} to {show(delay.optimized, 'min')}. "
                "Other objective components outweigh the additional delay."
            )
        if improved:
            findings.append(
                "Better than the baseline: "
                + "; ".join(self._change(m) for m in improved if m.metric != "operational_cost")
                + "."
            )
        if worsened:
            findings.append(
                "Worse than the baseline: " + "; ".join(self._change(m) for m in worsened) + "."
            )
        elif improved:
            findings.append("No metric with a preferred direction gets worse.")
        findings.append(status_sentence(e))
        recommendations = []
        if worsened:
            recommendations.append(
                "Review the metrics that get worse before preferring the optimized plan; the "
                "result depends on the chosen objective weights."
            )
        if e.optimized_stats.status == "FEASIBLE":
            recommendations.append(
                "Treat this plan as one valid candidate. A longer solver run could find a cheaper one."
            )
        return TradeoffOutput(
            summary=f"Trade-offs of the optimized schedule in {e.title}.",
            findings=[f for f in findings if f != "Better than the baseline: ."],
            recommendations=recommendations,
            tables=tables or [self._comparison_table(e)],
            charts=charts,
            limitations=[
                COST_NOTE,
                SYNTHETIC_NOTE,
                "Delay statistics ignore cancelled flights, so read them together with cancellations.",
            ],
            provenance=[self.provenance],
            scenario_id=e.scenario_id,
            cost_change=change,
            improved=[m.metric for m in improved],
            worsened=[m.metric for m in worsened],
        )


def register_optimization_tools(registry: ToolRegistry, store: OptimizationStore) -> None:
    t = OptimizationTools(store)
    ids = ", ".join(e.scenario_id for e in store.entries)
    note = f"Imported benchmark of a synthetic schedule; costs are hypothetical units. Ids: {ids}."
    specs: list[tuple[str, str, Any, Any, Any]] = [
        (
            "list_optimization_scenarios",
            "List the disruption scenarios with severity, solver status and optimality gap.",
            NoInput,
            ScenarioListOutput,
            t.list,
        ),
        (
            "get_optimization_results",
            "Full baseline and optimized results of one scenario, including schedule changes.",
            ScenarioInput,
            ScenarioOutput,
            t.results,
        ),
        (
            "compare_baseline_optimized",
            "Compare one metric across several scenarios, a disruption family or a severity level, "
            "and find the largest improvement.",
            CompareInput,
            ComparisonOutput,
            t.compare,
        ),
        (
            "explain_optimization_tradeoffs",
            "Explain why metrics improve or get worse in one scenario, using the objective's cost "
            "components. Use for 'why' questions.",
            ScenarioInput,
            TradeoffOutput,
            t.tradeoffs,
        ),
    ]
    for name, description, input_model, output_model, handler in specs:
        registry.register(
            Tool(name, f"{description} {note}", "optimization", input_model, output_model, handler)
        )
