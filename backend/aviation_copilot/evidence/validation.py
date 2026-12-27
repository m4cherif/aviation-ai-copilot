"""Deterministic checks on evidence and responses.

These checks catch specific, mechanical errors: dangling references, figures that appear in no
evidence, broken chart data, misleading solver language. They cannot prove that a statement
follows from its evidence, so passing them does not rule out a wrong answer.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

from aviation_copilot.evidence.collector import EvidenceLedger
from aviation_copilot.schemas import (
    Chart,
    Metric,
    Statement,
    Table,
    ValidationIssue,
)

UNITS = {
    "", "%", "min", "s", "flights", "passengers", "passenger-min", "rotations", "cost units",
    "percentage points",
}  # fmt: skip
REFERENCE = re.compile(r"\[(E\d+(?:\s*,\s*E\d+)*)\]")
NUMBER = re.compile(r"(?<![\w.,#-])[-+−]?\d[\d,]*(?:\.\d+)?(?![\w]|-\d|\.\d)")
DATE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b|\b\d{1,2}:\d{2}\b")
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
NEGATED = re.compile(
    r"\b(?:not|no|never|cannot|without|nor|neither|unproven|isn't|doesn't)\b", re.I
)
MONEY = re.compile(
    r"[$€£]\s?\d|\b(?:dollars?|euros?|usd|eur)\b|\b(?:financial|monetary|cost|money)[ -]savings?\b|"
    r"\bsav(?:es?|ed|ing) (?:money|costs?)\b",
    re.I,
)
OPTIMAL_CLAIM = re.compile(
    r"\b(?:proven optimal|optimal (?:solution|schedule|plan|result)|best possible|"
    r"cannot be improved|global(?:ly)? optim\w+)\b",
    re.I,
)
GUARANTEE = re.compile(r"\bguarantee[sd]?\b|\balways (?:improves?|better)\b", re.I)
DIRECTIVE = re.compile(
    r"\b(?:must|should) (?:immediately |now )?(?:take ?off|land|divert|descend|climb|dispatch|"
    r"ground the)\b|\b(?:cleared|authori[sz]ed) (?:for|to)\b",
    re.I,
)


def references(text: str) -> set[str]:
    return {i.strip() for m in REFERENCE.finditer(text) for i in m[1].split(",")}


def _error(code: str, message: str) -> ValidationIssue:
    return ValidationIssue(code=code, severity="error", message=message)


def _walk(value: Any) -> Iterable[float | str]:
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)
    elif isinstance(value, str) or (isinstance(value, int | float) and not isinstance(value, bool)):
        yield value


def _parse(token: str) -> float:
    return abs(float(token.replace(",", "").replace("−", "-")))


class SupportedNumbers:
    """All figures that occur in the evidence, as values or inside its text."""

    def __init__(self, ledger: EvidenceLedger):
        payload: list[Any] = [o.model_dump(mode="json") for o in ledger.outputs.values()]
        payload += [e.passage.text for e in ledger.items if e.passage]
        payload += [e.arguments for e in ledger.items]
        payload += [[p.model_dump(mode="json") for p in e.provenance] for e in ledger.items]
        values: set[float] = set()
        texts = []
        for item in _walk(payload):
            if isinstance(item, str):
                texts.append(item)
                values |= {_parse(t) for t in NUMBER.findall(item)}
            else:
                values.add(abs(float(item)))
                if 0 < abs(item) <= 1:
                    values.add(abs(item) * 100)  # ratios may be written as percentages
        self._values = values
        self._text = "\n".join(texts)

    def supports(self, token: str) -> bool:
        number = _parse(token)
        decimals = len(token.split(".")[1]) if "." in token else 0
        tolerance = 0.5 * 10**-decimals + 1e-9
        return any(abs(value - number) <= tolerance for value in self._values)

    def unsupported(self, text: str) -> list[str]:
        text = REFERENCE.sub(" ", text)
        missing = [d for d in DATE.findall(text) if d not in self._text]
        text = DATE.sub(" ", text)
        text = re.sub(r"(?m)^\s*\d+[.)]\s", " ", text)  # list numbering
        return missing + [t for t in NUMBER.findall(text) if not self.supports(t)]


def check_evidence(ledger: EvidenceLedger) -> list[ValidationIssue]:
    issues = [
        _error("missing_provenance", f"{e.id} has no data provenance")
        for e in ledger.items
        if not e.provenance
    ]
    issues += check_metrics(ledger.metrics())
    issues += check_tables(ledger.tables())
    issues += check_charts(ledger.charts())
    return issues


def check_metrics(metrics: list[Metric]) -> list[ValidationIssue]:
    issues = []
    for m in metrics:
        if m.unit not in UNITS:
            issues.append(_error("unknown_unit", f"Metric {m.key} uses unknown unit '{m.unit}'"))
        if m.unit == "%" and m.value is not None and not -100 <= m.value <= 100:
            issues.append(_error("invalid_percentage", f"Metric {m.key} is {m.value}%"))
    return issues


def check_tables(tables: list[Table]) -> list[ValidationIssue]:
    issues = []
    for table in tables:
        for column in table.columns:
            if column.unit not in UNITS:
                issues.append(_error("unknown_unit", f"{table.id} uses unit '{column.unit}'"))
            values = [row.get(column.key) for row in table.rows]
            if any(column.key not in row for row in table.rows):
                issues.append(_error("invalid_table", f"{table.id} lacks values for {column.key}"))
            elif column.numeric and any(isinstance(v, str) for v in values):
                issues.append(_error("invalid_table", f"{table.id}/{column.key} is not numeric"))
    return issues


def check_charts(charts: list[Chart]) -> list[ValidationIssue]:
    issues = []
    for chart in charts:
        if chart.unit not in UNITS:
            issues.append(_error("unknown_unit", f"{chart.id} uses unit '{chart.unit}'"))
        if not chart.data:
            issues.append(_error("invalid_chart", f"{chart.id} has no data"))
        for row in chart.data:
            values = [row.get(s.key) for s in chart.series]
            if row.get(chart.x_key) is None or any(
                v is not None and (isinstance(v, str | bool)) for v in values
            ):
                issues.append(_error("invalid_chart", f"{chart.id} has a malformed data point"))
                break
    return issues


def check_language(texts: Iterable[str], ledger: EvidenceLedger) -> list[ValidationIssue]:
    """Misleading solver, cost and operational language, judged sentence by sentence."""
    statuses = {
        getattr(o, "scenario_id", ""): getattr(o, "status", None) for o in ledger.outputs.values()
    }
    dumped = json.dumps([o.model_dump(mode="json") for o in ledger.outputs.values()])
    has_feasible = "FEASIBLE" in statuses.values() or '"FEASIBLE"' in dumped
    has_optimal = '"OPTIMAL"' in dumped or "OPTIMAL:" in dumped
    optimization = any(e.kind == "optimization_result" for e in ledger.items)
    issues = []
    for text in texts:
        for sentence in SENTENCE.split(text):
            if DIRECTIVE.search(sentence):
                issues.append(
                    _error("operational_directive", f"Operational directive: {sentence[:120]}")
                )
            if NEGATED.search(sentence):
                continue
            if optimization and MONEY.search(sentence):
                issues.append(
                    _error(
                        "monetary_claim", f"Hypothetical cost presented as money: {sentence[:120]}"
                    )
                )
            if optimization and GUARANTEE.search(sentence):
                issues.append(_error("guarantee_claim", f"Unsupported guarantee: {sentence[:120]}"))
            if OPTIMAL_CLAIM.search(sentence) and (
                re.search(r"\bfeasible\b", sentence, re.I)
                if has_optimal
                else (optimization and has_feasible)
            ):
                issues.append(
                    _error("optimality_claim", f"FEASIBLE result called optimal: {sentence[:120]}")
                )
    return issues


def check_response(
    answer: str,
    statements: list[Statement],
    recommendations: list[Statement],
    ledger: EvidenceLedger,
    extra_text: Iterable[str] = (),
) -> list[ValidationIssue]:
    issues = []
    cited = references(answer) | {
        i for s in [*statements, *recommendations] for i in s.evidence_ids
    }
    if unknown := sorted(cited - ledger.ids):
        issues.append(_error("invalid_reference", f"Unknown evidence: {', '.join(unknown)}"))
    if ledger.items and not references(answer):
        issues.append(_error("missing_citation", "The answer cites no evidence"))
    issues += [
        _error("uncited_finding", f"Finding without evidence: {s.text[:120]}")
        for s in statements
        if not s.evidence_ids
    ]
    issues += [
        _error("unsupported_recommendation", f"Recommendation without evidence: {s.text[:120]}")
        for s in recommendations
        if not s.evidence_ids
    ]
    texts = [answer, *extra_text, *(s.text for s in [*statements, *recommendations])]
    supported = SupportedNumbers(ledger)
    missing = list(dict.fromkeys(n for t in texts for n in supported.unsupported(t)))
    if missing:
        issues.append(
            _error("unsupported_number", f"Figures without evidence: {', '.join(missing[:10])}")
        )
    issues += check_language(texts, ledger)
    return issues


CHECKS = [
    "evidence references exist",
    "answer, findings and recommendations cite evidence",
    "figures occur in the evidence",
    "chart, table and unit integrity",
    "data provenance present",
    "solver, cost and operational wording",
]
