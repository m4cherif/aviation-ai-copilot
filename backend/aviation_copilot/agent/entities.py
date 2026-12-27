"""Rule-based entity extraction."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date

from aviation_copilot.integrations.optimization import OptimizationStore
from aviation_copilot.memory import Entities

AIRPORT_ALIASES = {
    "atlanta": "ATL",
    "hartsfield": "ATL",
    "charlotte": "CLT",
    "denver": "DEN",
    "dallas": "DFW",
    "fort worth": "DFW",
    "las vegas": "LAS",
    "vegas": "LAS",
    "los angeles": "LAX",
    "orlando": "MCO",
    "chicago": "ORD",
    "o'hare": "ORD",
    "phoenix": "PHX",
    "seattle": "SEA",
    "sea-tac": "SEA",
}
WORDLIKE_CODES = {"DEN", "LAS", "SEA"}
"""Codes that are ordinary words in lower case, so they must be written in capitals."""

OUTSIDE_AIRPORTS = {
    "new york": "New York",
    "jfk": "JFK",
    "laguardia": "LaGuardia",
    "lga": "LGA",
    "newark": "Newark",
    "ewr": "EWR",
    "boston": "Boston",
    "bos": "BOS",
    "san francisco": "San Francisco",
    "sfo": "SFO",
    "miami": "Miami",
    "mia": "MIA",
    "houston": "Houston",
    "iah": "IAH",
    "minneapolis": "Minneapolis",
    "detroit": "Detroit",
    "philadelphia": "Philadelphia",
    "washington": "Washington",
    "san diego": "San Diego",
    "salt lake city": "Salt Lake City",
    "honolulu": "Honolulu",
    "london": "London",
    "heathrow": "Heathrow",
    "lhr": "LHR",
    "paris": "Paris",
    "cdg": "CDG",
    "frankfurt": "Frankfurt",
    "amsterdam": "Amsterdam",
    "istanbul": "Istanbul",
    "dubai": "Dubai",
    "dxb": "DXB",
    "doha": "Doha",
    "singapore": "Singapore",
    "tokyo": "Tokyo",
    "toronto": "Toronto",
}
OUTSIDE_AIRLINES = {
    "emirates": "Emirates",
    "qatar airways": "Qatar Airways",
    "lufthansa": "Lufthansa",
    "british airways": "British Airways",
    "ryanair": "Ryanair",
    "easyjet": "easyJet",
    "air france": "Air France",
    "klm": "KLM",
    "etihad": "Etihad",
    "turkish airlines": "Turkish Airlines",
    "air canada": "Air Canada",
    "hawaiian": "Hawaiian Airlines",
    "allegiant": "Allegiant Air",
}
AIRLINE_ALIASES = {
    "american airlines": "AA",
    "american": "AA",
    "alaska": "AS",
    "jetblue": "B6",
    "delta": "DL",
    "frontier": "F9",
    "envoy": "MQ",
    "spirit": "NK",
    "psa": "OH",
    "skywest": "OO",
    "united": "UA",
    "southwest": "WN",
    "republic": "YX",
}
FAMILY_PATTERNS = [
    ("combined", r"\bcombin(?:ed|ation)\b"),
    ("aircraft_unavailability", r"aircraft[ -](?:unavailab\w+|outages?|breakdowns?)"),
    ("gate_closure", r"gate[ -]clos\w+|closed gates?"),
    ("incoming_delays", r"(?:incoming|inbound)[ -](?:flight )?delays?"),
    (
        "turnaround_increase",
        r"turnaround[ -](?:time )?(?:increase\w*|extension\w*)|"
        r"(?:longer|increased) turnarounds?",
    ),
    ("normal", r"normal (?:operations?|scenario|day)"),
]
SEASONS = {"winter": (12, 2), "spring": (3, 5), "summer": (6, 8), "autumn": (9, 11)}
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTHS |= {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name and name != "May"}
MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))


@dataclass
class Catalog:
    """What the available data contains; used to resolve and check references."""

    airports: list[str]
    airlines: list[str]
    start: date
    end: date
    optimization: OptimizationStore

    @property
    def scenario_ids(self) -> list[str]:
        return [e.scenario_id for e in self.optimization.entries]


@dataclass
class Extraction:
    entities: Entities
    outside: list[str] = field(default_factory=list)
    """Named airports or airlines that the dataset does not contain."""


def _month_range(year: int, first: int, last: int) -> tuple[date, date]:
    return date(year, first, 1), date(year, last, calendar.monthrange(year, last)[1])


def count_months(q: str) -> int:
    """Number of different months named in a lower-case question."""
    names = {MONTHS[m] for m in re.findall(rf"\b({MONTH})\b", q) if len(m) > 3 and m != "march"}
    return len(names)


def _dates(q: str, catalog: Catalog) -> tuple[date | None, date | None]:
    m: re.Match[str] | None
    exact = re.findall(r"\b(\d{4})-(\d{2})-(\d{2})\b", q)
    if exact:
        try:
            days = sorted(date(int(y), int(m), int(d)) for y, m, d in exact)
            return days[0], days[-1]
        except ValueError:
            return None, None
    if m := re.search(r"\b(20\d{2})-(0[1-9]|1[0-2])\b", q):
        return _month_range(int(m[1]), int(m[2]), int(m[2]))
    named = [
        (MONTHS[m[1]], int(m[2]) if m[2] else None)
        for m in re.finditer(rf"\b({MONTH})\b\.?(?:,? (?:of )?(20\d{{2}}))?", q)
        if m[2]
        or (m[1] not in ("may", "march", "mar", "sep", "dec", "jan") and len(m[1]) > 3)
        or re.search(rf"\b(?:in|during|for|since|of|and|to|about) {m[1]}\b", q)
    ]
    if named:
        spans = []
        for month, given in named[:2]:
            year = given
            if year is None:  # the dataset covers each calendar month once
                year = catalog.start.year if month >= catalog.start.month else catalog.end.year
            spans.append(_month_range(year, month, month))
        return min(s[0] for s in spans), max(s[1] for s in spans)
    for season, (first, last) in SEASONS.items():
        if re.search(rf"\b{season}\b", q):
            if season == "winter":
                return date(catalog.start.year, 12, 1), _month_range(catalog.end.year, 2, 2)[1]
            return _month_range(catalog.end.year, first, last)
    if m := re.search(r"\b(?:in|during|for|year|since) (19\d{2}|20\d{2})\b", q):
        return date(int(m[1]), 1, 1), date(int(m[1]), 12, 31)
    return None, None


def extract(question: str, catalog: Catalog) -> Extraction:
    q = question.lower().replace("’", "'")
    found: list[tuple[int, str]] = []
    for alias, code in AIRPORT_ALIASES.items():
        found += [(m.start(), code) for m in re.finditer(rf"\b{re.escape(alias)}\b", q)]
    for m in re.finditer(r"\b[A-Za-z]{3}\b", question):
        code = m[0].upper()
        if code in catalog.airports and (m[0].isupper() or code not in WORDLIKE_CODES):
            found.append((m.start(), code))
    airports = list(dict.fromkeys(code for _, code in sorted(found)))
    match: re.Match[str] | None

    origin = destination = None
    names = "|".join(
        [re.escape(a) for a in AIRPORT_ALIASES] + [c.lower() for c in catalog.airports]
    )

    def code_of(text: str) -> str:
        return AIRPORT_ALIASES.get(text, text.upper())

    pair = re.search(rf"\b({names})\s*(?:-|–|→|->|to)\s*({names})\b", q)
    if pair:
        origin, destination = code_of(pair[1]), code_of(pair[2])
    else:
        if match := re.search(
            rf"\b(?:from|departing|leaving|out of|departures? (?:from|at)) ({names})\b", q
        ):
            origin = code_of(match[1])
        if match := re.search(
            rf"\b(?:into|arriving (?:at|in)|arrivals? (?:at|in|to)|to) ({names})\b", q
        ):
            destination = code_of(match[1])
    if re.search(r"\bfrom (?:or|and) to\b|\bto (?:or|and) from\b", q):  # both directions
        origin = destination = None
    if origin == destination and origin is not None:
        destination = None

    airlines = [
        (m.start(), code)
        for alias, code in AIRLINE_ALIASES.items()
        for m in re.finditer(rf"\b{alias}\b", q)
        if code in catalog.airlines
    ]
    airlines += [
        (m.start(), m[0])
        for m in re.finditer(r"\b(?:[A-Z]{2}|[A-Z]\d)\b", question)
        if m[0] in catalog.airlines
    ]

    family = next((f for f, pattern in FAMILY_PATTERNS if re.search(pattern, q)), None)
    severity = None
    if match := re.search(r"\b(low|moderate|severe)\b", q):
        severity = match[1]
    scenario_ids = [s for s in catalog.scenario_ids if re.search(rf"\b{s}\b", q)]
    if not scenario_ids and family:
        if family == "normal":
            scenario_ids = ["normal"] if "normal" in catalog.scenario_ids else []
        elif severity and f"{family}_{severity}" in catalog.scenario_ids:
            scenario_ids = [f"{family}_{severity}"]
    if scenario_ids and scenario_ids != ["normal"] and family is None:
        entry = catalog.optimization.get(scenario_ids[0])
        family = entry.family if entry else None

    departure, arrival = re.search(r"\bdepart", q), re.search(r"\barriv", q)
    kind = (
        "departure"
        if departure and not arrival
        else "arrival"
        if arrival and not departure
        else None
    )
    start, end = _dates(q, catalog)
    outside = [
        label
        for alias, label in (OUTSIDE_AIRPORTS | OUTSIDE_AIRLINES).items()
        if re.search(rf"\b{re.escape(alias)}\b", q)
    ]
    return Extraction(
        entities=Entities(
            airports=airports,
            origin=origin,
            destination=destination,
            airlines=list(dict.fromkeys(code for _, code in sorted(airlines))),
            start_date=start,
            end_date=end,
            scenario_ids=scenario_ids,
            family=family,
            severity=severity,
            kind=kind,
        ),
        outside=list(dict.fromkeys(outside)),
    )
