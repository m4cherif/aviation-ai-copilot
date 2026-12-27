"""Adapter for AI Flight Operations Optimization.

Reads the exported benchmark (``results.json``, ``results.csv``) and the per-scenario results.
Files are untrusted input: they are validated against the published schema and cross-checked
before use. Nothing here imports or modifies the other project.
"""

from __future__ import annotations

import csv
import json
import logging
import math
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aviation_copilot.schemas import DataKind, Provenance

logger = logging.getLogger(__name__)

SOURCE_URL = "https://github.com/m4cherif/ai-flight-operations-optimization"
Severity = Literal["none", "low", "moderate", "severe"]
SolveStatus = Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"]
SEVERITY_ORDER = {"none": 0, "low": 1, "moderate": 2, "severe": 3}


class OptimizationDataError(RuntimeError):
    """An export is missing, malformed or inconsistent."""


class External(BaseModel):
    """External schema: unknown fields are dropped, known ones are checked."""

    model_config = ConfigDict(extra="ignore", frozen=True)


class SolverStats(External):
    solver: str
    status: SolveStatus
    objective_value: float | None = None
    best_bound: float | None = None
    optimality_gap: float | None = None
    wall_time_seconds: float
    num_variables: int | None = None
    num_constraints: int | None = None
    message: str


class MetricComparison(External):
    metric: str
    label: str
    unit: str
    higher_is_better: bool | None
    baseline: float | None
    optimized: float | None
    difference: float | None
    improvement_percent: float | None


class ScenarioResult(External):
    scenario_id: str = Field(pattern=r"^[a-z0-9_]{1,64}$")
    family: str
    name: str
    severity: Severity
    disruptions: int
    baseline_stats: SolverStats
    optimized_stats: SolverStats
    baseline_valid: bool
    optimized_valid: bool | None
    comparison: tuple[MetricComparison, ...]

    def metric(self, key: str) -> MetricComparison:
        for item in self.comparison:
            if item.metric == key:
                return item
        raise OptimizationDataError(f"{self.scenario_id} has no metric '{key}'")

    @property
    def title(self) -> str:
        return self.name if self.severity == "none" else f"{self.name} ({self.severity})"


class BenchmarkReport(External):
    generated_at: str
    dataset: str
    synthetic: bool
    environment: dict[str, str]
    config: dict[str, dict[str, float | int | bool]]
    entries: tuple[ScenarioResult, ...] = Field(min_length=1)


class Disruption(External):
    disruption_id: str
    type: str
    resource_ids: tuple[str, ...]
    window: dict[str, int] | None = None
    minutes: int | None = None
    constraint: str


class CostBreakdown(External):
    delay: float
    passenger_delay: float
    cancellation: float
    aircraft_reassignment: float
    gate_reassignment: float
    total: float


class Reason(External):
    code: str
    evidence: str
    text: str


class ScenarioRecommendation(External):
    category: str
    title: str
    detail: str
    reasons: tuple[Reason, ...] = ()
    flight_ids: tuple[str, ...] = ()


class FlightChange(External):
    """A leg whose optimized plan differs from the published schedule."""

    flight_id: str
    route: str
    passengers: int
    cancelled: bool
    delay_min: int | None
    planned_aircraft: str
    assigned_aircraft: str | None
    planned_gate: str
    assigned_gate: str | None


class ScenarioDetail(External):
    scenario_id: str
    description: str
    disruptions: tuple[Disruption, ...]
    baseline_cost: CostBreakdown
    optimized_cost: CostBreakdown | None
    validation_rules: tuple[str, ...]
    recommendations: tuple[ScenarioRecommendation, ...]
    changes: tuple[FlightChange, ...]


class LiveRunSummary(BaseModel):
    """Bounded result of a confirmed live optimization run."""

    scenario_id: str
    status: SolveStatus
    objective_value: float | None
    optimality_gap: float | None
    wall_time_seconds: float
    comparison: tuple[MetricComparison, ...]
    notes: list[str]


def parse_run_result(raw: dict[str, Any]) -> ScenarioDetail:
    """Reduce a full ``RunResult`` export to what the Copilot explains."""
    try:
        scenario = raw["scenario"]
        optimized = raw["optimized"]
        plans = {p["flight_id"]: p for p in optimized.get("plans") or []}
        changes = []
        for flight in raw["problem"]["flights"]:
            plan = plans.get(flight["flight_id"])
            if plan is None:
                continue
            delay = None if plan["cancelled"] else plan["departure"] - flight["scheduled_departure"]
            if (
                plan["cancelled"]
                or delay
                or plan["aircraft_id"] != flight["scheduled_aircraft"]
                or plan["gate_id"] != flight["scheduled_gate"]
            ):
                changes.append(
                    FlightChange(
                        flight_id=flight["flight_id"],
                        route=f"{flight['origin']}-{flight['destination']}",
                        passengers=flight["demand"],
                        cancelled=plan["cancelled"],
                        delay_min=delay,
                        planned_aircraft=flight["scheduled_aircraft"],
                        assigned_aircraft=plan["aircraft_id"],
                        planned_gate=flight["scheduled_gate"],
                        assigned_gate=plan["gate_id"],
                    )
                )
        metrics = optimized.get("metrics")
        return ScenarioDetail(
            scenario_id=scenario["scenario_id"],
            description=scenario["description"],
            disruptions=scenario["disruptions"],
            baseline_cost=raw["baseline"]["metrics"]["cost"],
            optimized_cost=metrics["cost"] if metrics else None,
            validation_rules=(optimized.get("validation") or {}).get("rules_checked", ()),
            recommendations=raw["recommendations"],
            changes=tuple(changes),
        )
    except (KeyError, TypeError, ValidationError) as error:
        raise OptimizationDataError(f"Unexpected scenario export: {error}") from error


def _check_report(report: BenchmarkReport) -> None:
    ids = [e.scenario_id for e in report.entries]
    if len(set(ids)) != len(ids):
        raise OptimizationDataError("Duplicate scenario ids")
    for entry in report.entries:
        for m in entry.comparison:
            if m.baseline is None or m.optimized is None or m.difference is None:
                continue
            if not math.isclose(m.optimized - m.baseline, m.difference, abs_tol=1e-6):
                raise OptimizationDataError(
                    f"{entry.scenario_id}/{m.metric}: difference does not match its operands"
                )
        stats = entry.optimized_stats
        if stats.status == "OPTIMAL" and (stats.optimality_gap or 0) > 1e-6:
            raise OptimizationDataError(f"{entry.scenario_id}: OPTIMAL with a non-zero gap")


def _check_csv(report: BenchmarkReport, path: Path) -> None:
    """The CSV and JSON exports must describe the same run."""
    with path.open(encoding="utf-8", newline="") as handle:
        rows = {(r["scenario_id"], r["metric"]): r for r in csv.DictReader(handle)}
    for entry in report.entries:
        for m in entry.comparison:
            row = rows.get((entry.scenario_id, m.metric))
            if row is None:
                raise OptimizationDataError(f"CSV lacks {entry.scenario_id}/{m.metric}")
            for value, text in ((m.baseline, row["baseline"]), (m.optimized, row["optimized"])):
                if value is not None and not math.isclose(value, float(text), rel_tol=1e-3):
                    raise OptimizationDataError(f"CSV and JSON differ: {entry.scenario_id}")


class OptimizationStore:
    """Validated, read-only access to exported benchmark results."""

    def __init__(self, report: BenchmarkReport, details_dir: Path, *, full: bool, origin: str):
        self.report = report
        self.origin = origin
        self._details_dir = details_dir
        self._full = full
        self._entries = {e.scenario_id: e for e in report.entries}
        self._details: dict[str, ScenarioDetail] = {}

    @classmethod
    def load(cls, bundled: Path, export_dir: Path | None = None) -> OptimizationStore:
        """Prefer a configured checkout of the other project, else the bundled copy."""
        if export_dir is not None:
            try:
                return cls._read(
                    export_dir / "benchmarks",
                    export_dir / "frontend" / "public" / "demo",
                    full=True,
                    origin="configured export directory",
                )
            except OptimizationDataError as error:
                logger.warning("Configured optimization export rejected, using bundle: %s", error)
        return cls._read(bundled, bundled / "details", full=False, origin="bundled copy")

    @classmethod
    def _read(cls, directory: Path, details: Path, *, full: bool, origin: str) -> OptimizationStore:
        try:
            report = BenchmarkReport.model_validate_json(
                (directory / "results.json").read_text("utf-8")
            )
            _check_report(report)
            _check_csv(report, directory / "results.csv")
        except (OSError, ValidationError, KeyError, ValueError) as error:
            raise OptimizationDataError(f"Cannot read benchmark export: {error}") from error
        return cls(report, details, full=full, origin=origin)

    @property
    def entries(self) -> tuple[ScenarioResult, ...]:
        return self.report.entries

    @property
    def families(self) -> list[str]:
        return list(dict.fromkeys(e.family for e in self.entries))

    def get(self, scenario_id: str) -> ScenarioResult | None:
        return self._entries.get(scenario_id)

    def detail(self, scenario_id: str) -> ScenarioDetail | None:
        if scenario_id not in self._entries:  # also prevents path traversal
            return None
        if scenario_id not in self._details:
            path = self._details_dir / f"{scenario_id}.json"
            try:
                raw = json.loads(path.read_text("utf-8"))
                detail = parse_run_result(raw) if self._full else ScenarioDetail.model_validate(raw)
                expected = self._entries[scenario_id].optimized_stats.objective_value
                cost = detail.optimized_cost
                if (
                    cost is not None
                    and expected is not None
                    and not math.isclose(cost.total, expected, abs_tol=0.01)
                ):
                    raise OptimizationDataError("cost breakdown does not match the objective")
            except (OSError, ValueError, OptimizationDataError) as error:
                logger.warning("No usable detail for %s: %s", scenario_id, error)
                return None
            self._details[scenario_id] = detail
        return self._details[scenario_id]

    def provenance(self) -> Provenance:
        return Provenance(
            dataset_id="optimization_benchmark",
            name="AI Flight Operations Optimization benchmark",
            kind=DataKind.OPTIMIZATION_RESULT,
            source=f"{SOURCE_URL} ({self.origin}), run {self.report.generated_at}",
            license="MIT",
            coverage=f"{len(self.entries)} scenarios on a synthetic 96-leg hub schedule",
        )


class OptimizationApiError(RuntimeError):
    """The optimization service is unavailable or rejected the request."""


class OptimizationApiClient:
    """Optional client for the live service. The URL comes only from server configuration.

    Endpoints follow the project's FastAPI source: ``GET /health`` and
    ``POST /api/v1/optimize`` (body: ``scenario_id`` and ``solver``).
    """

    def __init__(
        self, base_url: str, time_limit: float, transport: httpx.BaseTransport | None = None
    ):
        self._time_limit = time_limit
        self._client = httpx.Client(
            base_url=base_url,
            follow_redirects=False,
            transport=transport,
            timeout=httpx.Timeout(time_limit + 30, connect=3),
        )

    def _send(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> Any:
        try:
            response = self._client.request(method, path, json=json_body)
        except httpx.TimeoutException as error:
            raise OptimizationApiError("The optimization service timed out") from error
        except httpx.HTTPError as error:
            raise OptimizationApiError("The optimization service is not reachable") from error
        if response.status_code == 429:
            raise OptimizationApiError("Another optimization is running; try again later")
        if response.status_code != 200:
            raise OptimizationApiError(f"The service answered with HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as error:
            raise OptimizationApiError("The service returned invalid JSON") from error

    def healthy(self) -> bool:
        try:
            return bool(self._send("GET", "/health").get("status") == "ok")
        except (OptimizationApiError, AttributeError):
            return False

    def optimize(self, scenario_id: str, workers: int = 4) -> LiveRunSummary:
        raw = self._send(
            "POST",
            "/api/v1/optimize",
            {
                "scenario_id": scenario_id,
                "solver": {"time_limit_seconds": self._time_limit, "num_workers": workers},
            },
        )
        try:
            stats = SolverStats.model_validate(raw["optimized"]["stats"])
            comparison = tuple(MetricComparison.model_validate(c) for c in raw["comparison"])
        except (KeyError, TypeError, ValidationError) as error:
            raise OptimizationApiError("The service returned an unexpected schema") from error
        notes = ["Synthetic scenario. Costs are hypothetical units, not money."]
        if stats.status == "FEASIBLE":
            notes.append("FEASIBLE: a valid schedule, not proven optimal.")
        return LiveRunSummary(
            scenario_id=scenario_id,
            status=stats.status,
            objective_value=stats.objective_value,
            optimality_gap=stats.optimality_gap,
            wall_time_seconds=stats.wall_time_seconds,
            comparison=comparison,
            notes=notes,
        )
