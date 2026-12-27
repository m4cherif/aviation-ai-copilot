"""Tools over the structured flight data."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from aviation_copilot.analytics.flights import (
    CAUSES,
    DelayKind,
    FlightAnalytics,
    FlightFilter,
    GroupBy,
    GroupStats,
)
from aviation_copilot.schemas import Chart, Column, Metric, Model, Scalar, Series, Table, ToolOutput
from aviation_copilot.tools.registry import Tool, ToolInputError, ToolRegistry

MIN_RELIABLE = 100
"""Groups below this size are flagged as small samples."""

NO_CONTEXT = (
    "The dataset has no aircraft, passenger, crew or weather-observation fields, so it shows "
    "where delays occur, not why an individual flight was late."
)
SUBSET = (
    "Covers only flights between the ten busiest airports of the source data, not whole airline "
    "or airport operations."
)

STAT_COLUMNS = [
    Column(key="flights", label="Flights", numeric=True),
    Column(key="avg_dep_delay", label="Avg departure delay", unit="min", numeric=True),
    Column(key="late_dep_pct", label="Late departures", unit="%", numeric=True),
    Column(key="avg_arr_delay", label="Avg arrival delay", unit="min", numeric=True),
    Column(key="late_arr_pct", label="Late arrivals", unit="%", numeric=True),
    Column(key="cancelled_pct", label="Cancelled", unit="%", numeric=True),
]


def rounded(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def number(value: float | None, unit: str = "", digits: int = 1) -> str:
    if value is None:
        return "not available"
    text = f"{value:,}" if isinstance(value, int) else f"{value:,.{digits}f}"
    return text + (unit if unit == "%" else f" {unit}" if unit else "")


def stats_row(s: GroupStats, label: str) -> dict[str, Scalar]:
    return {
        "group": label,
        "flights": s.flights,
        "avg_dep_delay": rounded(s.avg_dep_delay),
        "late_dep_pct": rounded(s.late_dep_pct),
        "avg_arr_delay": rounded(s.avg_arr_delay),
        "late_arr_pct": rounded(s.late_arr_pct),
        "cancelled_pct": rounded(s.cancelled_pct, 2),
    }


def stats_table(table_id: str, title: str, first: str, rows: list[dict[str, Scalar]]) -> Table:
    return Table(
        id=table_id,
        title=title,
        columns=[Column(key="group", label=first), *STAT_COLUMNS],
        rows=rows,
    )


def stats_metrics(s: GroupStats) -> list[Metric]:
    return [
        Metric(key="flights", label="Flights", value=s.flights, unit=""),
        Metric(
            key="avg_dep_delay",
            label="Average departure delay",
            value=rounded(s.avg_dep_delay),
            unit="min",
            note="Early departures count as negative",
        ),
        Metric(
            key="late_dep_pct",
            label="Departures 15+ min late",
            value=rounded(s.late_dep_pct),
            unit="%",
        ),
        Metric(
            key="avg_arr_delay",
            label="Average arrival delay",
            value=rounded(s.avg_arr_delay),
            unit="min",
            note="Early arrivals count as negative",
        ),
        Metric(
            key="late_arr_pct",
            label="Arrivals 15+ min late",
            value=rounded(s.late_arr_pct),
            unit="%",
        ),
        Metric(key="cancelled_pct", label="Cancelled", value=rounded(s.cancelled_pct, 2), unit="%"),
    ]


class FlightStatsOutput(ToolOutput):
    stats: GroupStats | None = None


class FlightDetailsInput(FlightFilter):
    flight_id: str | None = Field(
        None, max_length=40, description="Dataset flight id, e.g. 'UA1175-20260115-ORD'"
    )
    flight_number: int | None = Field(None, ge=1, le=9999)
    status: Literal["any", "late", "cancelled", "diverted"] = "any"
    limit: int = Field(10, ge=1, le=25)

    @model_validator(mode="after")
    def _specific(self) -> FlightDetailsInput:
        if not (self.flight_id or self.flight_number or self.origin or self.destination):
            raise ValueError("give a flight_id, a flight_number, an origin or a destination")
        return self


class FlightDetailsOutput(ToolOutput):
    total_matches: int


class DelayInput(FlightFilter):
    group_by: GroupBy = Field("month", description="Dimension used to break down the delays")
    min_flights: int = Field(MIN_RELIABLE, ge=1, le=100_000, description="Hide smaller groups")


class GroupedOutput(ToolOutput):
    overall: GroupStats | None = None
    groups: list[GroupStats] = []


class CompareAirportsInput(Model):
    airports: list[str] = Field(min_length=2, max_length=10, description="IATA codes to compare")
    airline: str | None = Field(None, description="Restrict to one airline code")
    start_date: date | None = Field(None, description="First flight date, YYYY-MM-DD")
    end_date: date | None = Field(None, description="Last flight date, YYYY-MM-DD")

    @field_validator("airports")
    @classmethod
    def _distinct(cls, value: list[str]) -> list[str]:
        codes = list(dict.fromkeys(v.strip().upper() for v in value))
        if len(codes) < 2:
            raise ValueError("at least two different airports are required")
        return codes


class AirportComparison(Model):
    airport: str
    name: str
    departures: GroupStats
    arrivals: GroupStats


class CompareAirportsOutput(ToolOutput):
    airports: list[AirportComparison] = []


class CompareAirlinesInput(FlightFilter):
    airlines: list[str] = Field([], max_length=14, description="Airline codes; empty means all")
    min_flights: int = Field(1_000, ge=1, le=100_000, description="Hide smaller airlines")


RouteSort = Literal[
    "avg_dep_delay", "avg_arr_delay", "late_dep_pct", "late_arr_pct", "cancelled_pct", "flights"
]
SORT_LABEL: dict[str, tuple[str, str]] = {
    "avg_dep_delay": ("average departure delay", "min"),
    "avg_arr_delay": ("average arrival delay", "min"),
    "late_dep_pct": ("share of late departures", "%"),
    "late_arr_pct": ("share of late arrivals", "%"),
    "cancelled_pct": ("cancellation rate", "%"),
    "flights": ("number of flights", ""),
}


class RouteInput(FlightFilter):
    sort_by: RouteSort = Field("avg_dep_delay", description="Metric used to rank the routes")
    descending: bool = Field(True, description="True ranks the highest value first")
    limit: int = Field(10, ge=1, le=90)
    min_flights: int = Field(500, ge=1, le=100_000, description="Hide routes with fewer flights")


class CancellationInput(FlightFilter):
    group_by: GroupBy = "month"


class CancellationReason(Model):
    reason: str
    flights: int
    share_pct: float


class CancellationOutput(ToolOutput):
    overall: GroupStats | None = None
    reasons: list[CancellationReason] = []


class DistributionInput(FlightFilter):
    kind: DelayKind = Field("arrival", description="Departure or arrival delays")


class DistributionOutput(ToolOutput):
    flights: int = 0
    percentiles: dict[str, float] = {}
    bins: dict[str, int] = {}


class CauseShare(Model):
    cause: str
    minutes: int
    share_pct: float


class CausesOutput(ToolOutput):
    late_flights: int = 0
    causes: list[CauseShare] = []


def empty[T: ToolOutput](output: type[T], f: FlightFilter, tools: FlightTools) -> T:
    return output(
        summary=f"No flights match: {f.describe()}.",
        limitations=[f"The dataset covers {tools.provenance.coverage}."],
        provenance=[tools.provenance],
        no_data=True,
    )


class FlightTools:
    def __init__(self, analytics: FlightAnalytics):
        self.data = analytics
        self.provenance = analytics.db.flight_provenance()

    def group_label(self, group_by: str, key: str) -> str:
        if group_by == "airline":
            return f"{self.data.airlines[key]} ({key})"
        if group_by in ("origin", "destination"):
            return f"{self.data.airports[key]['city']} ({key})"
        return key

    def _limits(self, stats: GroupStats) -> list[str]:
        limits = [SUBSET]
        if stats.flights < MIN_RELIABLE:
            limits.append(f"Only {stats.flights} flights match; treat the figures as anecdotal.")
        return limits

    # get_flight_summary
    def summary(self, f: FlightFilter) -> FlightStatsOutput:
        s = self.data.overall(f)
        if not s.flights:
            return empty(FlightStatsOutput, f, self)
        return FlightStatsOutput(
            summary=(
                f"{s.flights:,} flights ({f.describe()}): average departure delay "
                f"{number(s.avg_dep_delay, 'min')}, average arrival delay "
                f"{number(s.avg_arr_delay, 'min')}, {number(s.cancelled_pct, '%', 2)} cancelled."
            ),
            findings=[
                f"{number(s.late_dep_pct, '%')} of departures left and {number(s.late_arr_pct, '%')} "
                "of arrivals landed at least 15 minutes late.",
                f"The median arrival delay is {number(s.median_arr_delay, 'min', 0)}, below the "
                f"average of {number(s.avg_arr_delay, 'min')}: a minority of long delays raises "
                "the average."
                if (s.median_arr_delay or 0) < (s.avg_arr_delay or 0)
                else f"The median arrival delay is {number(s.median_arr_delay, 'min', 0)}.",
                f"{s.cancelled:,} flights were cancelled and {s.diverted:,} diverted.",
            ],
            metrics=stats_metrics(s),
            limitations=self._limits(s),
            provenance=[self.provenance],
            stats=s,
        )

    # get_flight_details
    def details(self, q: FlightDetailsInput) -> FlightDetailsOutput:
        base = FlightFilter(**{k: getattr(q, k) for k in FlightFilter.model_fields})
        rows, total = self.data.rows(
            base,
            status=q.status,
            flight_id=q.flight_id,
            flight_number=q.flight_number,
            limit=q.limit,
        )
        if not rows:
            return FlightDetailsOutput(
                summary="No individual flight matches these criteria.",
                limitations=[f"The dataset covers {self.provenance.coverage}."],
                provenance=[self.provenance],
                no_data=True,
                total_matches=0,
            )
        for row in rows:
            row["status"] = (
                "Cancelled" if row["cancelled"] else "Diverted" if row["diverted"] else "Operated"
            )
        shown = len(rows)
        return FlightDetailsOutput(
            summary=f"{total:,} matching flight(s); showing the first {shown}.",
            findings=[
                f"{r['flight_id']}: {r['status'].lower()}, departure delay "  # type: ignore[union-attr]
                f"{number(r['dep_delay_min'], 'min')}, arrival delay "  # type: ignore[arg-type]
                f"{number(r['arr_delay_min'], 'min')}."  # type: ignore[arg-type]
                for r in rows[:3]
            ],
            tables=[
                Table(
                    id="flights",
                    title="Matching flights",
                    columns=[
                        Column(key="flight_id", label="Flight"),
                        Column(key="flight_date", label="Date"),
                        Column(key="origin", label="From"),
                        Column(key="destination", label="To"),
                        Column(key="sched_dep", label="Sched. dep. (local)"),
                        Column(key="sched_arr", label="Sched. arr. (local)"),
                        Column(key="dep_delay_min", label="Dep. delay", unit="min", numeric=True),
                        Column(key="arr_delay_min", label="Arr. delay", unit="min", numeric=True),
                        Column(key="status", label="Status"),
                    ],
                    rows=rows,
                    note=f"{shown} of {total:,} matches, in schedule order",
                )
            ],
            provenance=[self.provenance],
            total_matches=total,
        )

    # analyze_departure_delays / analyze_arrival_delays
    def delays(self, q: DelayInput, kind: DelayKind) -> GroupedOutput:
        overall = self.data.overall(q)
        if not overall.flights:
            return empty(GroupedOutput, q, self)
        groups = self.data.grouped(q, q.group_by, min_flights=q.min_flights)
        avg, late = ("avg_dep_delay", "late_dep_pct")
        if kind == "arrival":
            avg, late = ("avg_arr_delay", "late_arr_pct")
        ordered = q.group_by in ("month", "weekday", "hour")
        ranked = sorted(
            (g for g in groups if getattr(g, avg) is not None), key=lambda g: -getattr(g, avg)
        )
        shown = groups if ordered else ranked[:15]
        labels = {g.group: self.group_label(q.group_by, g.group) for g in groups}
        findings = [
            f"Overall {kind} delay averages {number(getattr(overall, avg), 'min')}; "
            f"{number(getattr(overall, late), '%')} of flights are at least 15 minutes late."
        ]
        if len(ranked) > 1:
            top, low = ranked[0], ranked[-1]
            findings.append(
                f"Highest average {kind} delay by {q.group_by}: {labels[top.group]} with "
                f"{number(getattr(top, avg), 'min')} ({number(getattr(top, late), '%')} late, "
                f"{top.flights:,} flights)."
            )
            findings.append(
                f"Lowest: {labels[low.group]} with {number(getattr(low, avg), 'min')} "
                f"({number(getattr(low, late), '%')} late, {low.flights:,} flights)."
            )
        limits = self._limits(overall)
        if q.min_flights > 1:
            limits.append(f"Groups with fewer than {q.min_flights:,} flights are not shown.")
        limits.append(NO_CONTEXT)
        label = f"Average {kind} delay"
        return GroupedOutput(
            summary=f"{kind.capitalize()} delays by {q.group_by} for {q.describe()}.",
            findings=findings,
            metrics=[
                Metric(key=avg, label=label, value=rounded(getattr(overall, avg)), unit="min"),
                Metric(
                    key=late,
                    label=f"{kind.capitalize()}s 15+ min late",
                    value=rounded(getattr(overall, late)),
                    unit="%",
                ),
                Metric(key="flights", label="Flights", value=overall.flights, unit=""),
            ],
            tables=[
                stats_table(
                    f"{kind}_delays",
                    f"Delay statistics by {q.group_by}",
                    q.group_by.capitalize(),
                    [stats_row(g, labels[g.group]) for g in shown],
                )
            ],
            charts=[
                Chart(
                    id=f"{kind}_delays",
                    title=f"{label} by {q.group_by}",
                    kind="line" if q.group_by == "month" else "bar",
                    x_key="group",
                    series=[Series(key=avg, label=label)],
                    unit="min",
                    data=[{"group": g.group, avg: rounded(getattr(g, avg))} for g in shown],
                    horizontal=not ordered,
                )
            ]
            if len(shown) > 1
            else [],
            limitations=limits,
            provenance=[self.provenance],
            overall=overall,
            groups=groups,
        )

    # analyze_delay_causes
    def causes(self, f: FlightFilter) -> CausesOutput:
        items, flights = self.data.causes(f)
        if not flights:
            return empty(CausesOutput, f, self)
        causes = [CauseShare(cause=n, minutes=m, share_pct=s) for n, m, s in items]
        rows: list[dict[str, Scalar]] = [
            {"cause": c.cause, "minutes": c.minutes, "share_pct": rounded(c.share_pct)}
            for c in causes
        ]
        return CausesOutput(
            summary=f"Reported causes of delay for {flights:,} late arrivals ({f.describe()}).",
            findings=[
                f"{causes[0].cause} accounts for {number(causes[0].share_pct, '%')} of reported delay "
                f"minutes, followed by {causes[1].cause} with {number(causes[1].share_pct, '%')}.",
                f"Extreme weather is reported for "
                f"{number(next(c.share_pct for c in causes if 'weather' in c.cause), '%')} of the "
                "minutes; less severe weather is included in the National Aviation System category.",
            ],
            metrics=[Metric(key="late_flights", label="Late arrivals", value=flights, unit="")],
            tables=[
                Table(
                    id="causes",
                    title="Reported delay causes",
                    columns=[
                        Column(key="cause", label="Cause"),
                        Column(key="minutes", label="Delay minutes", unit="min", numeric=True),
                        Column(key="share_pct", label="Share", unit="%", numeric=True),
                    ],
                    rows=rows,
                )
            ],
            charts=[
                Chart(
                    id="causes",
                    title="Share of reported delay minutes by cause",
                    kind="bar",
                    x_key="cause",
                    series=[Series(key="share_pct", label="Share of delay minutes")],
                    unit="%",
                    data=[{"cause": r["cause"], "share_pct": r["share_pct"]} for r in rows],
                    horizontal=True,
                )
            ],
            limitations=[
                "Causes are reported by the airlines, and only for arrivals at least 15 minutes late.",
                SUBSET,
            ],
            provenance=[self.provenance],
            late_flights=flights,
            causes=causes,
        )

    # compare_airports
    def compare_airports(self, q: CompareAirportsInput) -> CompareAirportsOutput:
        base = FlightFilter(airline=q.airline, start_date=q.start_date, end_date=q.end_date)
        self.data.check_codes(q.airports, [q.airline])
        items = []
        for code in q.airports:
            departures, arrivals = self.data.airport_role(code, base)
            items.append(
                AirportComparison(
                    airport=code,
                    name=self.data.airports[code]["name"],
                    departures=departures,
                    arrivals=arrivals,
                )
            )
        if not any(i.departures.flights for i in items):
            return empty(CompareAirportsOutput, base, self)
        rows: list[dict[str, Scalar]] = [
            {
                "airport": f"{self.data.airports[i.airport]['city']} ({i.airport})",
                "departures": i.departures.flights,
                "avg_dep_delay": rounded(i.departures.avg_dep_delay),
                "late_dep_pct": rounded(i.departures.late_dep_pct),
                "avg_arr_delay": rounded(i.arrivals.avg_arr_delay),
                "late_arr_pct": rounded(i.arrivals.late_arr_pct),
                "cancelled_pct": rounded(i.departures.cancelled_pct, 2),
            }
            for i in items
        ]
        findings = []
        measures: list[tuple[str, str, int, Callable[[AirportComparison], float | None]]] = [
            ("average departure delay", "min", 1, lambda i: i.departures.avg_dep_delay),
            ("average arrival delay", "min", 1, lambda i: i.arrivals.avg_arr_delay),
            ("share of cancelled departures", "%", 2, lambda i: i.departures.cancelled_pct),
        ]
        for label, unit, digits, value in measures:
            valid = sorted((v, i.airport) for i in items if (v := value(i)) is not None)
            if len(valid) > 1:
                low, high = valid[0], valid[-1]
                findings.append(
                    f"{low[1]} has the lowest {label} ({number(low[0], unit, digits)}), "
                    f"{high[1]} the highest ({number(high[0], unit, digits)})."
                )
        busiest = max(items, key=lambda i: i.departures.flights)
        findings.append(
            f"{busiest.airport} has the most departures in the dataset ({busiest.departures.flights:,})."
        )
        return CompareAirportsOutput(
            summary=f"Comparison of {', '.join(q.airports)} ({base.describe()}).",
            findings=findings,
            metrics=[
                Metric(
                    key=f"avg_dep_delay_{i.airport.lower()}",
                    label=f"{i.airport} average departure delay",
                    value=rounded(i.departures.avg_dep_delay),
                    unit="min",
                )
                for i in items[:4]
            ],
            tables=[
                Table(
                    id="airports",
                    title="Airport comparison",
                    columns=[
                        Column(key="airport", label="Airport"),
                        Column(key="departures", label="Departures", numeric=True),
                        *STAT_COLUMNS[1:],
                    ],
                    rows=rows,
                    note="Departure and cancellation figures by origin, arrival figures by destination",
                )
            ],
            charts=[
                Chart(
                    id="airports",
                    title="Average delay by airport",
                    kind="bar",
                    x_key="airport",
                    series=[
                        Series(key="avg_dep_delay", label="Departure delay"),
                        Series(key="avg_arr_delay", label="Arrival delay"),
                    ],
                    unit="min",
                    data=[
                        {
                            "airport": i.airport,
                            "avg_dep_delay": rounded(i.departures.avg_dep_delay),
                            "avg_arr_delay": rounded(i.arrivals.avg_arr_delay),
                        }
                        for i in items
                    ],
                )
            ],
            limitations=[
                SUBSET,
                "Differences are descriptive. Airline mix, schedule and weather are not controlled for.",
            ],
            provenance=[self.provenance],
            airports=items,
        )

    # compare_airlines
    def compare_airlines(self, q: CompareAirlinesInput) -> GroupedOutput:
        wanted = [a.strip().upper() for a in q.airlines]
        self.data.check_codes([], wanted)
        overall = self.data.overall(q)
        if not overall.flights:
            return empty(GroupedOutput, q, self)
        groups = self.data.grouped(q, "airline", min_flights=1 if wanted else q.min_flights)
        if wanted:
            groups = [g for g in groups if g.group in wanted]
        if not groups:
            return empty(GroupedOutput, q, self)
        ranked = sorted(groups, key=lambda g: g.late_arr_pct if g.late_arr_pct is not None else 999)
        labels = {g.group: self.group_label("airline", g.group) for g in groups}
        best, worst = ranked[0], ranked[-1]
        findings = [
            f"{labels[best.group]} has the lowest share of late arrivals "
            f"({number(best.late_arr_pct, '%')} of {best.flights:,} flights)."
        ]
        if len(ranked) > 1:
            findings.append(
                f"{labels[worst.group]} has the highest ({number(worst.late_arr_pct, '%')} of "
                f"{worst.flights:,} flights)."
            )
        limits = [
            SUBSET,
            "Airlines fly different routes, hours and seasons; the ranking is not adjusted for this.",
        ]
        small = [labels[g.group] for g in groups if g.flights < 1_000]
        if small:
            limits.append(f"Fewer than 1,000 flights, so less reliable: {', '.join(small)}.")
        if not wanted:
            limits.append(f"Airlines with fewer than {q.min_flights:,} flights are not shown.")
        return GroupedOutput(
            summary=f"Comparison of {len(groups)} airlines ({q.describe()}).",
            findings=findings,
            metrics=[
                Metric(
                    key=f"late_arr_pct_{g.group.lower()}",
                    label=f"{labels[g.group]} late arrivals",
                    value=rounded(g.late_arr_pct),
                    unit="%",
                )
                for g in (groups if len(groups) <= 3 else [best, worst])
            ],
            tables=[
                stats_table(
                    "airlines",
                    "Airline comparison",
                    "Airline",
                    [stats_row(g, labels[g.group]) for g in ranked],
                )
            ],
            charts=[
                Chart(
                    id="airlines",
                    title="Arrivals 15+ minutes late by airline",
                    kind="bar",
                    x_key="airline",
                    series=[Series(key="late_arr_pct", label="Late arrivals")],
                    unit="%",
                    data=[
                        {
                            "airline": self.data.airlines[g.group],
                            "late_arr_pct": rounded(g.late_arr_pct),
                        }
                        for g in ranked
                    ],
                    horizontal=True,
                )
            ],
            limitations=limits,
            provenance=[self.provenance],
            overall=overall,
            groups=groups,
        )

    # analyze_route_performance
    def routes(self, q: RouteInput) -> GroupedOutput:
        single = bool(q.origin and q.destination)
        if single and q.origin == q.destination:
            raise ToolInputError("Origin and destination are the same airport")
        overall = self.data.overall(q)
        if not overall.flights:
            return empty(GroupedOutput, q, self)
        groups = self.data.grouped(q, "route", min_flights=1 if single else q.min_flights)
        if not groups:
            return empty(GroupedOutput, q, self)
        label, unit = SORT_LABEL[q.sort_by]
        ranked = sorted(
            (g for g in groups if getattr(g, q.sort_by) is not None),
            key=lambda g: getattr(g, q.sort_by),
            reverse=q.descending,
        )[: q.limit]
        if single:
            findings = [
                f"{ranked[0].group}: {overall.flights:,} flights, average departure "
                f"delay {number(overall.avg_dep_delay, 'min')}, average arrival delay "
                f"{number(overall.avg_arr_delay, 'min')}, {number(overall.late_arr_pct, '%')} of "
                f"arrivals late, {number(overall.cancelled_pct, '%', 2)} cancelled."
            ]
            metrics = stats_metrics(overall)
        else:
            word = "highest" if q.descending else "lowest"
            findings = [
                f"{ranked[0].group} has the {word} {label}: "
                f"{number(getattr(ranked[0], q.sort_by), unit, 2 if unit == '%' else 1)} over "
                f"{ranked[0].flights:,} flights.",
            ]
            if len(ranked) > 2:
                findings.append(
                    "Next: "
                    + ", ".join(
                        f"{g.group} ({number(getattr(g, q.sort_by), unit, 2 if unit == '%' else 1)})"
                        for g in ranked[1:3]
                    )
                    + "."
                )
            metrics = [
                Metric(
                    key=f"{q.sort_by}_top",
                    label=f"{ranked[0].group} {label}",
                    value=rounded(getattr(ranked[0], q.sort_by), 2 if unit == "%" else 1),
                    unit=unit,
                ),
                Metric(key="routes", label="Routes compared", value=len(groups), unit=""),
            ]
        limits = self._limits(overall)
        if not single:
            limits.append(f"Routes with fewer than {q.min_flights:,} flights are not ranked.")
        limits.append("Each direction is a separate route.")
        return GroupedOutput(
            summary=(
                f"Performance of {ranked[0].group}."
                if single
                else f"Routes ranked by {label} ({q.describe()})."
            ),
            findings=findings,
            metrics=metrics,
            tables=[
                stats_table(
                    "routes", "Route performance", "Route", [stats_row(g, g.group) for g in ranked]
                )
            ],
            charts=[
                Chart(
                    id="routes",
                    title=f"Routes by {label}",
                    kind="bar",
                    x_key="route",
                    series=[Series(key=q.sort_by, label=label.capitalize())],
                    unit=unit,
                    data=[
                        {
                            "route": g.group,
                            q.sort_by: rounded(getattr(g, q.sort_by), 2 if unit == "%" else 1),
                        }
                        for g in ranked
                    ],
                    horizontal=True,
                )
            ]
            if len(ranked) > 1
            else [],
            limitations=limits,
            provenance=[self.provenance],
            overall=overall,
            groups=ranked,
        )

    # get_cancellation_statistics
    def cancellations(self, q: CancellationInput) -> CancellationOutput:
        overall = self.data.overall(q)
        if not overall.flights:
            return empty(CancellationOutput, q, self)
        reasons = [
            CancellationReason(reason=n, flights=c, share_pct=100 * c / overall.cancelled)
            for n, c in self.data.cancellation_reasons(q)
        ]
        groups = self.data.grouped(q, q.group_by, min_flights=MIN_RELIABLE)
        ordered = q.group_by in ("month", "weekday", "hour")
        if not ordered:
            groups = sorted(groups, key=lambda g: -(g.cancelled_pct or 0))[:15]
        findings = [
            f"{overall.cancelled:,} of {overall.flights:,} flights were cancelled "
            f"({number(overall.cancelled_pct, '%', 2)})."
        ]
        if reasons:
            findings.append(
                f"Most frequent reported reason: {reasons[0].reason} "
                f"({number(reasons[0].share_pct, '%')} of cancellations)."
            )
        if len(groups) > 1:
            top = max(groups, key=lambda g: g.cancelled_pct or 0)
            findings.append(
                f"Highest cancellation rate by {q.group_by}: "
                f"{self.group_label(q.group_by, top.group)} with {number(top.cancelled_pct, '%', 2)}."
            )
        tables = [
            Table(
                id="cancellations",
                title=f"Cancellations by {q.group_by}",
                columns=[
                    Column(key="group", label=q.group_by.capitalize()),
                    Column(key="flights", label="Flights", numeric=True),
                    Column(key="cancelled", label="Cancelled", numeric=True),
                    Column(key="cancelled_pct", label="Rate", unit="%", numeric=True),
                ],
                rows=[
                    {
                        "group": self.group_label(q.group_by, g.group),
                        "flights": g.flights,
                        "cancelled": g.cancelled,
                        "cancelled_pct": rounded(g.cancelled_pct, 2),
                    }
                    for g in groups
                ],
            )
        ]
        if reasons:
            tables.append(
                Table(
                    id="reasons",
                    title="Reported cancellation reasons",
                    columns=[
                        Column(key="reason", label="Reason"),
                        Column(key="flights", label="Cancelled flights", numeric=True),
                        Column(key="share_pct", label="Share", unit="%", numeric=True),
                    ],
                    rows=[
                        {
                            "reason": r.reason,
                            "flights": r.flights,
                            "share_pct": rounded(r.share_pct),
                        }
                        for r in reasons
                    ],
                )
            )
        return CancellationOutput(
            summary=f"Cancellation statistics for {q.describe()}.",
            findings=findings,
            metrics=[
                Metric(
                    key="cancelled_pct",
                    label="Cancellation rate",
                    value=rounded(overall.cancelled_pct, 2),
                    unit="%",
                ),
                Metric(
                    key="cancelled", label="Cancelled flights", value=overall.cancelled, unit=""
                ),
                Metric(key="flights", label="Scheduled flights", value=overall.flights, unit=""),
            ],
            tables=tables,
            charts=[
                Chart(
                    id="cancellations",
                    title=f"Cancellation rate by {q.group_by}",
                    kind="line" if q.group_by == "month" else "bar",
                    x_key="group",
                    series=[Series(key="cancelled_pct", label="Cancellation rate")],
                    unit="%",
                    data=[
                        {"group": g.group, "cancelled_pct": rounded(g.cancelled_pct, 2)}
                        for g in groups
                    ],
                    horizontal=not ordered,
                )
            ]
            if len(groups) > 1
            else [],
            limitations=self._limits(overall),
            provenance=[self.provenance],
            overall=overall,
            reasons=reasons,
        )

    # get_delay_distribution
    def distribution(self, q: DistributionInput) -> DistributionOutput:
        d = self.data.distribution(q, q.kind)
        n = d["n"]
        if not n:
            return empty(DistributionOutput, q, self)
        names = ("p10", "p25", "p50", "p75", "p90", "p95", "p99")
        p = dict(zip(names, d["q"], strict=True))
        early = sum(c for label, c in d["bins"] if label.endswith("early"))
        rows: list[dict[str, Scalar]] = [
            {"delay": label, "flights": count, "share_pct": round(100 * count / n, 1)}
            for label, count in d["bins"]
        ]
        return DistributionOutput(
            summary=f"Distribution of {q.kind} delays over {n:,} flights ({q.describe()}).",
            findings=[
                f"{100 * early / n:.1f}% of flights are ahead of schedule; the median {q.kind} delay "
                f"is {number(p['p50'], 'min', 0)}.",
                f"The distribution has a long right tail: 90% of flights are at or below "
                f"{number(p['p90'], 'min', 0)}, 99% at or below {number(p['p99'], 'min', 0)}, and the "
                f"maximum is {number(d['maximum'], 'min')}.",
                f"The mean is {number(d['mean'], 'min')}, so the average alone describes a typical "
                "flight poorly.",
            ],
            metrics=[
                Metric(key="p50", label="Median", value=rounded(p["p50"]), unit="min"),
                Metric(key="mean", label="Mean", value=rounded(d["mean"]), unit="min"),
                Metric(key="p90", label="90th percentile", value=rounded(p["p90"]), unit="min"),
                Metric(key="p99", label="99th percentile", value=rounded(p["p99"]), unit="min"),
            ],
            tables=[
                Table(
                    id="distribution",
                    title=f"{q.kind.capitalize()} delay distribution",
                    columns=[
                        Column(key="delay", label="Delay (min)"),
                        Column(key="flights", label="Flights", numeric=True),
                        Column(key="share_pct", label="Share", unit="%", numeric=True),
                    ],
                    rows=rows,
                    note="Bins have unequal widths",
                )
            ],
            charts=[
                Chart(
                    id="distribution",
                    title=f"Share of flights by {q.kind} delay (bins of unequal width)",
                    kind="bar",
                    x_key="delay",
                    series=[Series(key="share_pct", label="Share of flights")],
                    unit="%",
                    data=[{"delay": r["delay"], "share_pct": r["share_pct"]} for r in rows],
                )
            ],
            limitations=[
                SUBSET,
                "Cancelled and diverted flights have no arrival delay, so they are not included."
                if q.kind == "arrival"
                else "Flights without a recorded departure delay, mostly cancelled ones, are not "
                "included.",
            ],
            provenance=[self.provenance],
            flights=n,
            percentiles=p,
            bins=dict(d["bins"]),
        )

    # get_operational_trends
    def trends(self, f: FlightFilter) -> GroupedOutput:
        overall = self.data.overall(f)
        if not overall.flights:
            return empty(GroupedOutput, f, self)
        groups = self.data.grouped(f, "month")
        rated = [g for g in groups if g.late_arr_pct is not None]
        findings = []
        if len(rated) > 1:
            worst = max(rated, key=lambda g: g.late_arr_pct or 0)
            best = min(rated, key=lambda g: g.late_arr_pct or 0)
            busiest = max(groups, key=lambda g: g.flights)
            findings = [
                f"Late arrivals peak in {worst.group} ({number(worst.late_arr_pct, '%')}) and are "
                f"lowest in {best.group} ({number(best.late_arr_pct, '%')}).",
                f"The busiest month is {busiest.group} with {busiest.flights:,} flights.",
            ]
        return GroupedOutput(
            summary=f"Monthly trends for {f.describe()}.",
            findings=findings,
            metrics=stats_metrics(overall),
            tables=[
                stats_table(
                    "trends",
                    "Monthly performance",
                    "Month",
                    [stats_row(g, g.group) for g in groups],
                )
            ],
            charts=[
                Chart(
                    id="trends_late",
                    title="Flights 15+ minutes late by month",
                    kind="line",
                    x_key="group",
                    series=[
                        Series(key="late_dep_pct", label="Late departures"),
                        Series(key="late_arr_pct", label="Late arrivals"),
                    ],
                    unit="%",
                    data=[
                        {
                            "group": g.group,
                            "late_dep_pct": rounded(g.late_dep_pct),
                            "late_arr_pct": rounded(g.late_arr_pct),
                        }
                        for g in groups
                    ],
                )
            ]
            if len(groups) > 1
            else [],
            limitations=[
                *self._limits(overall),
                "One year of data cannot separate seasonality from one-off events.",
            ],
            provenance=[self.provenance],
            overall=overall,
            groups=groups,
        )


def register_flight_tools(registry: ToolRegistry, analytics: FlightAnalytics) -> None:
    t = FlightTools(analytics)
    period = (
        f"Data: {t.provenance.coverage}. Airports: {', '.join(analytics.airports)}. "
        "Delays are in minutes, early flights negative; 'late' means 15 minutes or more."
    )
    specs: list[tuple[str, str, Any, Any, Any]] = [
        (
            "get_flight_summary",
            "Overall flight count, average and median delays, share of late flights and "
            "cancellation rate for any filter.",
            FlightFilter,
            FlightStatsOutput,
            t.summary,
        ),
        (
            "get_flight_details",
            "List individual flights with their times, delays and status. Use only for questions "
            "about specific flights.",
            FlightDetailsInput,
            FlightDetailsOutput,
            t.details,
        ),
        (
            "analyze_departure_delays",
            "Departure delays broken down by month, weekday, scheduled departure hour, airline, "
            "origin, destination or route.",
            DelayInput,
            GroupedOutput,
            lambda q: t.delays(q, "departure"),
        ),
        (
            "analyze_arrival_delays",
            "Arrival delays broken down by month, weekday, scheduled departure hour, airline, "
            "origin, destination or route.",
            DelayInput,
            GroupedOutput,
            lambda q: t.delays(q, "arrival"),
        ),
        (
            "analyze_delay_causes",
            f"Airline-reported causes of late arrivals: {', '.join(CAUSES.values())}.",
            FlightFilter,
            CausesOutput,
            t.causes,
        ),
        (
            "compare_airports",
            "Compare two or more airports on departure delay, arrival delay and cancellations.",
            CompareAirportsInput,
            CompareAirportsOutput,
            t.compare_airports,
        ),
        (
            "compare_airlines",
            "Compare selected airlines, or rank all of them, on punctuality and cancellations.",
            CompareAirlinesInput,
            GroupedOutput,
            t.compare_airlines,
        ),
        (
            "analyze_route_performance",
            "Statistics of one route (set origin and destination), or a ranking of routes by a "
            "chosen metric.",
            RouteInput,
            GroupedOutput,
            t.routes,
        ),
        (
            "get_cancellation_statistics",
            "Cancellation rate, reported reasons and a breakdown by the chosen dimension.",
            CancellationInput,
            CancellationOutput,
            t.cancellations,
        ),
        (
            "get_delay_distribution",
            "Histogram and percentiles of departure or arrival delays.",
            DistributionInput,
            DistributionOutput,
            t.distribution,
        ),
        (
            "get_operational_trends",
            "Month-by-month volume, punctuality and cancellations.",
            FlightFilter,
            GroupedOutput,
            t.trends,
        ),
    ]
    for name, description, input_model, output_model, handler in specs:
        registry.register(
            Tool(name, f"{description} {period}", "flights", input_model, output_model, handler)
        )
