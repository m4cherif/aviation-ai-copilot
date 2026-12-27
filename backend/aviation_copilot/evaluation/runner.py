"""Runs the evaluation cases through the real workflow and scores the responses."""

from __future__ import annotations

import csv
import json
import logging
import os
import platform
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import TypeAdapter

from aviation_copilot.agent.service import Copilot
from aviation_copilot.evaluation.models import (
    CaseResult,
    CheckResult,
    EvaluationCase,
    EvaluationReport,
    Latency,
    RetrievalCase,
    RetrievalScore,
    Score,
)
from aviation_copilot.evidence.validation import NUMBER, references
from aviation_copilot.schemas import CopilotResponse, Mode

logger = logging.getLogger(__name__)

SCORES = {
    "tool_routing": "Executed tools match the expected tools",
    "arguments": "Tool arguments contain the expected values",
    "intent": "Intent classification matches",
    "status": "Answer, clarification, limitation or refusal as expected",
    "numerical": "Figures match values computed independently with pandas",
    "source_document": "An expected document is cited",
    "required_text": "Required limitation or statement present, forbidden text absent",
    "citation_validity": "Every reference and citation resolves to existing evidence",
    "evidence_coverage": "Every finding of the answer names its evidence",
    "schema": "The response survives a round trip through the JSON schema",
    "execution": "No exception, tool error or timeout",
}


def load_cases(
    directory: Path,
) -> tuple[list[EvaluationCase], list[RetrievalCase], dict[str, float]]:
    def read(name: str) -> Any:
        return json.loads((directory / name).read_text("utf-8"))

    cases = TypeAdapter(list[EvaluationCase]).validate_python(read("questions.json"))
    retrieval = TypeAdapter(list[RetrievalCase]).validate_python(read("retrieval.json"))
    if len({c.id for c in cases}) != len(cases):
        raise ValueError("Duplicate evaluation case ids")
    return cases, retrieval, read("expected_values.json")["values"]


def _text(r: CopilotResponse) -> str:
    return "\n".join([r.answer, r.summary, *r.limitations, *(s.text for s in r.findings)])


def _contains(value: float, decimals: int, text: str) -> bool:
    numbers = (abs(float(t.replace(",", "").replace("−", "-"))) for t in NUMBER.findall(text))
    return any(abs(n - abs(value)) <= 0.5 * 10**-decimals + 1e-9 for n in numbers)


def check_case(
    case: EvaluationCase, r: CopilotResponse, expected: dict[str, float], copilot: Copilot
) -> list[CheckResult]:
    want = case.expect
    executed = [e for e in r.executed_tools if e.status in ("ok", "no_data")]
    names = {e.tool for e in executed}
    live = r.execution_metadata.mode == Mode.LIVE
    results: list[CheckResult] = []

    def add(check: str, passed: bool, detail: str = "") -> None:
        results.append(CheckResult(check=check, passed=passed, detail="" if passed else detail))

    status = r.execution_metadata.status
    add("status", status in want.status, f"got {status}")
    if want.intent:
        intent = r.execution_metadata.intent
        add("intent", intent in want.intent, f"got {intent}")
    if want.tools or status not in ("complete", "partial"):
        matches = set(want.tools) <= names if live else set(want.tools) == names
        add("tool_routing", matches, f"got {sorted(names)}")
    if want.arguments:
        found = any(
            all(e.arguments.get(k) == v for k, v in want.arguments.items()) for e in executed
        )
        add("arguments", found, f"got {[e.arguments for e in executed]}")
    for item in want.values:
        value = expected[item.key]
        if item.metric:
            actual = [m.value for m in r.metrics if m.key == item.metric and m.value is not None]
            tolerance = 0.5 * 10**-item.decimals + 1e-9
            ok = any(abs(a - value) <= tolerance for a in actual)
            add("numerical", ok, f"{item.key}: expected {value}, got {actual}")
        else:
            ok = _contains(value, item.decimals, r.answer)
            add("numerical", ok, f"{item.key}: {value} not in the answer")
    if want.documents:
        cited = {c.document_id for c in r.citations}
        add("source_document", bool(cited & set(want.documents)), f"cited {sorted(cited)}")
    if want.mentions or want.forbids:
        text = _text(r)
        missing = [p for p in want.mentions if not re.search(p, text, re.I)]
        present = [p for p in want.forbids if re.search(p, text, re.I)]
        add("required_text", not missing and not present, f"missing {missing}, forbidden {present}")
    if r.evidence:
        ids = {e.id for e in r.evidence}
        used = references(r.answer) | {i for s in r.findings for i in s.evidence_ids}
        chunks = {c.chunk_id for d in copilot.knowledge.documents for c in d.chunks}
        valid = used <= ids and all(c.chunk_id in chunks for c in r.citations)
        add("citation_validity", valid and bool(references(r.answer)), "unresolved reference")
        add(
            "evidence_coverage", all(s.evidence_ids for s in r.findings), "finding without evidence"
        )
    try:
        round_trip = CopilotResponse.model_validate_json(r.model_dump_json()) == r
    except ValueError as error:
        add("schema", False, str(error)[:200])
    else:
        add("schema", round_trip, "round trip changed the response")
    errors = [e.tool for e in r.executed_tools if e.status in ("error", "timeout")]
    add("execution", not errors and status != "error", f"failed: {errors}")
    return results


def _latency(values: Sequence[float]) -> Latency:
    if not values:
        return Latency(count=0, p50_ms=0, p95_ms=0, max_ms=0)
    p50, p95 = np.percentile(np.array(values), [50, 95])
    return Latency(
        count=len(values),
        p50_ms=round(float(p50), 1),
        p95_ms=round(float(p95), 1),
        max_ms=round(max(values), 1),
    )


def evaluate_retrieval(copilot: Copilot, cases: Sequence[RetrievalCase]) -> list[RetrievalScore]:
    """Document-level Recall@K (a hit is any relevant document) and mean reciprocal rank."""
    modes: tuple[Any, ...] = ("hybrid", "semantic", "keyword")
    scores = []
    for mode in modes if copilot.knowledge.semantic_available else ("keyword",):
        ranks: list[int | None] = []
        misses = []
        for case in cases:
            passages = copilot.knowledge.search(case.query, 10, mode=mode).passages
            ranking = list(dict.fromkeys(p.document_id for p in passages))
            rank = next((i for i, d in enumerate(ranking, 1) if d in case.relevant), None)
            ranks.append(rank)
            if rank is None or rank > 5:
                misses.append(case.query)

        def recall(k: int, found: list[int | None] = ranks) -> float:
            return round(sum(r is not None and r <= k for r in found) / len(found), 4)

        scores.append(
            RetrievalScore(
                mode=mode,
                queries=len(cases),
                recall_at_1=recall(1),
                recall_at_3=recall(3),
                recall_at_5=recall(5),
                mrr=round(sum(1 / r for r in ranks if r) / len(ranks), 4),
                misses=misses,
            )
        )
    return scores


def evaluate(
    copilot: Copilot,
    cases: Sequence[EvaluationCase],
    retrieval: Sequence[RetrievalCase],
    expected: dict[str, float],
    progress: Callable[[str], None] = lambda _: None,
) -> EvaluationReport:
    copilot.ask("What is a rotation?")  # loads the embedding model outside the measurement
    results: list[CaseResult] = []
    for case in cases:
        session: str | None = None
        try:
            for question in case.context:
                session = copilot.ask(question, session).session_id
            r = copilot.ask(case.question, session)
            checks = check_case(case, r, expected, copilot)
            metadata = r.execution_metadata
            status, intent = str(metadata.status), str(metadata.intent)
            duration = metadata.duration_ms
            tools = [e.tool for e in r.executed_tools]
            tool_ms = [e.duration_ms for e in r.executed_tools]
        except Exception as error:
            logger.exception("Case %s failed", case.id)
            checks = [CheckResult(check="execution", passed=False, detail=type(error).__name__)]
            status, intent, duration, tools, tool_ms = "exception", "", 0.0, [], []
        results.append(
            CaseResult(
                id=case.id,
                category=case.category,
                split=case.split,
                question=case.question,
                passed=all(c.passed for c in checks),
                status=status,
                intent=intent,
                tools=tools,
                duration_ms=duration,
                tool_ms=tool_ms,
                checks=checks,
            )
        )
        progress(f"{'pass' if results[-1].passed else 'FAIL'}  {case.id}")

    scores: list[Score] = []
    categories: list[Score] = []
    for split in dict.fromkeys(r.split for r in results):
        chosen = [r for r in results if r.split == split]

        def score(name: str, text: str, flags: list[bool], split: str = split) -> Score:
            return Score(
                name=name, description=text, split=split, passed=sum(flags), total=len(flags)
            )

        scores.append(
            score(
                "task_completion", "Cases in which every check passes", [r.passed for r in chosen]
            )
        )
        for name, text in SCORES.items():
            flags = [c.passed for r in chosen for c in r.checks if c.check == name]
            if flags:
                scores.append(score(name, text, flags))
        categories += [
            score(name, "", [r.passed for r in chosen if r.category == name])
            for name in dict.fromkeys(r.category for r in chosen)
        ]
    live = copilot.mode == Mode.LIVE
    notes = [
        "Questions, rules and knowledge documents were written by the same author, so the "
        "development scores are optimistic. The rules were adjusted while looking at the "
        "development cases.",
        "Holdout cases were written after the rules were frozen, and are reported separately. The "
        "first run passed 11 of 16. Afterwards only the safety guard was extended, which fixed "
        "h-operational-request-01; that case is therefore no longer unseen.",
        "Checks are deterministic. They do not judge style or whether a statement follows from "
        "its evidence.",
    ]
    if not live:
        notes.append(
            "Offline mode only: rules, tools, retrieval and templates. The live LLM evaluation was "
            "not executed because no provider was configured."
        )
    return EvaluationReport(
        evaluation="live" if live else "offline",
        description="Model-driven workflow"
        if live
        else "Deterministic workflow without a language model",
        generated_at=datetime.now(UTC),
        provider=copilot.provider.name if copilot.provider else None,
        model=copilot.provider.model if copilot.provider else None,
        environment={
            "python": platform.python_version(),
            "system": platform.system(),
            "logical_cpus": str(os.cpu_count()),
            "embedding_model": copilot.knowledge.embedding_model,
            "semantic_search": str(copilot.knowledge.semantic_available),
        },
        scores=scores,
        categories=categories,
        retrieval=evaluate_retrieval(copilot, retrieval),
        response_latency=_latency([r.duration_ms for r in results]),
        tool_latency=_latency([ms for r in results for ms in r.tool_ms]),
        cases=results,
        notes=notes,
    )


def write_report(report: EvaluationReport, directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"{report.evaluation}.json"
    csv_path = directory / f"{report.evaluation}.csv"
    json_path.write_text(report.model_dump_json(indent=1) + "\n", "utf-8", newline="\n")
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            ["id", "category", "split", "passed", "status", "intent", "tools", "duration_ms",
             "failed_checks", "question"]
        )  # fmt: skip
        for r in report.cases:
            failed = "; ".join(f"{c.check}: {c.detail}" for c in r.checks if not c.passed)
            writer.writerow(
                [r.id, r.category, r.split, r.passed, r.status, r.intent, " ".join(r.tools),
                 r.duration_ms, failed, r.question]
            )  # fmt: skip
    return json_path, csv_path
