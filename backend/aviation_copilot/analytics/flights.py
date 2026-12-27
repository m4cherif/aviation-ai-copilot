"""Predefined flight queries.

SQL text is assembled only from the constants in this module. Every user-supplied value is a
bound parameter.

Definitions
* Delays are actual minus scheduled minutes; early flights are negative.
* A flight is late at 15 minutes or more, the BTS convention.
* Departure delay statistics cover flights with a recorded departure delay. BTS also
  reports one for a few flights that were cancelled after leaving the gate.
* Arrival delay statistics exclude cancelled and diverted flights, which have no arrival delay.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from aviation_copilot.analytics.database import AnalyticsDatabase
from aviation_copilot.schemas import Model, Scalar

LATE_MINUTES = 15
GroupBy = Literal["month", "weekday", "hour", "airline", "origin", "destination", "route"]
DelayKind = Literal["departure", "arrival"]

GROUP_SQL: dict[str, str] = {
    "month": "strftime(flight_date, '%Y-%m')",
    "weekday": "strftime(flight_date, '%a')",
    "hour": "(sched_dep_min // 60)",
    "airline": "airline",
    "origin": "origin",
    "destination": "destination",
    "route": "origin || '-' || destination",
}
GROUP_ORDER: dict[str, str] = {
    "month": "group_key",
    "weekday": "min(isodow(flight_date))",
    "hour": "group_key",
}
DELAY_COLUMN: dict[DelayKind, str] = {"departure": "dep_delay_min", "arrival": "arr_delay_min"}

STATS_SQL = f"""
    count(*) AS flights,
    count(*) FILTER (WHERE cancelled) AS cancelled,
    count(*) FILTER (WHERE diverted) AS diverted,
    100.0 * count(*) FILTER (WHERE cancelled) / nullif(count(*), 0) AS cancelled_pct,
    avg(dep_delay_min) AS avg_dep_delay,
    median(dep_delay_min) AS median_dep_delay,
    100.0 * count(*) FILTER (WHERE dep_delay_min >= {LATE_MINUTES})
        / nullif(count(dep_delay_min), 0) AS late_dep_pct,
    avg(arr_delay_min) AS avg_arr_delay,
    median(arr_delay_min) AS median_arr_delay,
    100.0 * count(*) FILTER (WHERE arr_delay_min >= {LATE_MINUTES})
        / nullif(count(arr_delay_min), 0) AS late_arr_pct
"""

CAUSES = {
    "cause_late_aircraft_min": "Late-arriving aircraft",
    "cause_carrier_min": "Air carrier",
    "cause_nas_min": "National Aviation System",
    "cause_weather_min": "Extreme weather",
    "cause_security_min": "Security",
}
CANCELLATION_REASONS = {
    "A": "Carrier",
    "B": "Weather",
    "C": "National Aviation System",
    "D": "Security",
}

DISTRIBUTION_BINS: list[tuple[str, int | None, int | None]] = [
    ("30+ early", None, -30),
    ("15 to 30 early", -30, -15),
    ("0 to 15 early", -15, 0),
    ("0 to 14 late", 0, 15),
    ("15 to 29 late", 15, 30),
    ("30 to 59 late", 30, 60),
    ("60 to 119 late", 60, 120),
    ("120 to 179 late", 120, 180),
    ("180+ late", 180, None),
]


class GroupStats(Model):
    """Performance of one group of flights. Percentages use the denominators documented above."""

    group: str
    flights: int
    cancelled: int
    diverted: int
    cancelled_pct: float | None
    avg_dep_delay: float | None
    median_dep_delay: float | None
    late_dep_pct: float | None
    avg_arr_delay: float | None
    median_arr_delay: float | None
    late_arr_pct: float | None


class FlightFilter(Model):
    """Optional restrictions shared by the flight tools. All values are combined with AND."""

    airline: str | None = Field(None, description="Two-character airline code, e.g. 'UA'")
    airport: str | None = Field(None, description="IATA code; matches origin or destination")
    origin: str | None = Field(None, description="IATA code of the departure airport")
    destination: str | None = Field(None, description="IATA code of the arrival airport")
    start_date: date | None = Field(None, description="First flight date, YYYY-MM-DD, inclusive")
    end_date: date | None = Field(None, description="Last flight date, YYYY-MM-DD, inclusive")

    @field_validator("airline", "airport", "origin", "destination", mode="before")
    @classmethod
    def _code(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        code = value.strip().upper()
        if not 2 <= len(code) <= 3 or not code.isalnum():
            raise ValueError("expected an airline or airport code")
        return code

    @model_validator(mode="after")
    def _dates(self) -> FlightFilter:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date is after end_date")
        return self

    def describe(self) -> str:
        parts = []
        if self.origin and self.destination:
            parts.append(f"route {self.origin}-{self.destination}")
        elif self.origin:
            parts.append(f"departures from {self.origin}")
        elif self.destination:
            parts.append(f"arrivals at {self.destination}")
        if self.airport:
            parts.append(f"flights from or to {self.airport}")
        if self.airline:
            parts.append(f"airline {self.airline}")
        if self.start_date or self.end_date:
            parts.append(f"{self.start_date or 'start'} to {self.end_date or 'end'}")
        return ", ".join(parts) or "all flights in the dataset"


def where(f: FlightFilter) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    for column in ("airline", "origin", "destination"):
        if (value := getattr(f, column)) is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    if f.airport:
        clauses.append("(origin = ? OR destination = ?)")
        params += [f.airport, f.airport]
    if f.start_date:
        clauses.append("flight_date >= ?")
        params.append(f.start_date)
    if f.end_date:
        clauses.append("flight_date <= ?")
        params.append(f.end_date)
    return ("WHERE " + " AND ".join(clauses) if clauses else ""), params


class UnknownCodeError(ValueError):
    """An airport or airline is not part of the dataset."""


class FlightAnalytics:
    def __init__(self, database: AnalyticsDatabase):
        self.db = database
        self.airports: dict[str, dict[str, Any]] = {
            r["airport"]: r for r in database.query("SELECT * FROM airports ORDER BY airport")
        }
        self.airlines: dict[str, str] = {
            r["airline"]: r["name"]
            for r in database.query("SELECT * FROM airlines ORDER BY airline")
        }

    def check_codes(self, airports: Sequence[str | None], airlines: Sequence[str | None]) -> None:
        for code in airports:
            if code and code not in self.airports:
                raise UnknownCodeError(
                    f"Airport {code} is not in the dataset. Available: {', '.join(self.airports)}"
                )
        for code in airlines:
            if code and code not in self.airlines:
                raise UnknownCodeError(
                    f"Airline {code} is not in the dataset. Available: {', '.join(self.airlines)}"
                )

    def _check(self, f: FlightFilter) -> None:
        self.check_codes([f.airport, f.origin, f.destination], [f.airline])

    def overall(self, f: FlightFilter) -> GroupStats:
        self._check(f)
        clause, params = where(f)
        row = self.db.query(f"SELECT {STATS_SQL} FROM flights {clause}", params)[0]
        return GroupStats(group="all", **row)

    def grouped(
        self, f: FlightFilter, group_by: GroupBy, *, min_flights: int = 0, limit: int = 1_000
    ) -> list[GroupStats]:
        self._check(f)
        clause, params = where(f)
        order = GROUP_ORDER.get(group_by, "flights DESC, group_key")
        rows = self.db.query(
            f"SELECT {GROUP_SQL[group_by]} AS group_key, {STATS_SQL} FROM flights {clause} "
            f"GROUP BY group_key HAVING count(*) >= ? ORDER BY {order}",
            [*params, min_flights],
            limit,
        )
        result = []
        for row in rows:
            key = row.pop("group_key")
            label = f"{key:02d}:00" if group_by == "hour" else str(key)
            result.append(GroupStats(group=label, **row))
        return result

    def airport_role(self, airport: str, f: FlightFilter) -> tuple[GroupStats, GroupStats]:
        """Statistics of an airport as origin and as destination."""
        base = f.model_dump(exclude={"origin", "destination", "airport"})
        return (
            self.overall(FlightFilter(**base, origin=airport)),
            self.overall(FlightFilter(**base, destination=airport)),
        )

    def causes(self, f: FlightFilter) -> tuple[list[tuple[str, int, float]], int]:
        """Reported delay minutes by cause for late arrivals, and the number of such flights."""
        self._check(f)
        clause, params = where(f)
        columns = ", ".join(f"coalesce(sum({c}), 0)::BIGINT AS {c}" for c in CAUSES)
        row = self.db.query(
            f"SELECT {columns}, count(cause_carrier_min) AS flights FROM flights {clause}",
            params,
        )[0]
        total = sum(row[c] for c in CAUSES)
        items = [
            (name, row[c], 100 * row[c] / total if total else 0.0) for c, name in CAUSES.items()
        ]
        return sorted(items, key=lambda i: -i[1]), row["flights"]

    def cancellation_reasons(self, f: FlightFilter) -> list[tuple[str, int]]:
        self._check(f)
        clause, params = where(f)
        prefix = f"{clause} AND" if clause else "WHERE"
        rows = self.db.query(
            f"SELECT cancellation_code AS code, count(*) AS n FROM flights {prefix} cancelled "
            "GROUP BY code ORDER BY n DESC, code",
            params,
        )
        return [(CANCELLATION_REASONS.get(r["code"], "Not reported"), r["n"]) for r in rows]

    def distribution(self, f: FlightFilter, kind: DelayKind) -> dict[str, Any]:
        self._check(f)
        clause, params = where(f)
        column = DELAY_COLUMN[kind]
        parts = []
        for index, (_, low, high) in enumerate(DISTRIBUTION_BINS):
            bounds = [f"{column} >= {low}"] if low is not None else []
            bounds += [f"{column} < {high}"] if high is not None else []
            parts.append(f"count(*) FILTER (WHERE {' AND '.join(bounds)}) AS b{index}")
        row = self.db.query(
            f"SELECT count({column}) AS n, avg({column}) AS mean, "
            f"quantile_cont({column}, [0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99]) AS q, "
            f"max({column}) AS maximum, {', '.join(parts)} FROM flights {clause}",
            params,
        )[0]
        row["bins"] = [
            (label, row.pop(f"b{index}")) for index, (label, _, _) in enumerate(DISTRIBUTION_BINS)
        ]
        return row

    def rows(
        self,
        f: FlightFilter,
        *,
        status: Literal["any", "late", "cancelled", "diverted"] = "any",
        flight_id: str | None = None,
        flight_number: int | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[dict[str, Scalar]], int]:
        """Individual flights in schedule order, with the total number of matches."""
        self._check(f)
        clause, params = where(f)
        extra = {
            "any": [],
            "late": [f"arr_delay_min >= {LATE_MINUTES}"],
            "cancelled": ["cancelled"],
            "diverted": ["diverted"],
        }[status]
        if flight_id is not None:
            extra.append("flight_id = ?")
            params.append(flight_id)
        if flight_number is not None:
            extra.append("flight_number = ?")
            params.append(flight_number)
        if extra:
            clause = (clause + " AND " if clause else "WHERE ") + " AND ".join(extra)
        total = self.db.query(f"SELECT count(*) AS n FROM flights {clause}", params)[0]["n"]
        rows = self.db.query(
            "SELECT flight_id, flight_date::VARCHAR AS flight_date, airline, flight_number, "
            "origin, destination, "
            "format('{:02d}:{:02d}', sched_dep_min // 60, sched_dep_min % 60) AS sched_dep, "
            "format('{:02d}:{:02d}', sched_arr_min // 60, sched_arr_min % 60) AS sched_arr, "
            "dep_delay_min, arr_delay_min, cancelled, diverted, cancellation_code, distance_mi "
            f"FROM flights {clause} ORDER BY flight_date, sched_dep_min, flight_id "
            "LIMIT ? OFFSET ?",
            [*params, limit, offset],
            limit,
        )
        return rows, total
