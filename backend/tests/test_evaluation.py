"""The evaluation framework: case files, scoring and reports."""

from __future__ import annotations

import csv
from pathlib import Path

from aviation_copilot.agent.service import Copilot
from aviation_copilot.config import PROJECT_ROOT
from aviation_copilot.evaluation.models import EvaluationReport, ExpectedValue
from aviation_copilot.evaluation.runner import check_case, evaluate, load_cases, write_report

CASES = PROJECT_ROOT / "evaluations" / "cases"


def test_case_files_are_consistent(copilot: Copilot) -> None:
    cases, retrieval, expected = load_cases(CASES)
    assert sum(c.split == "development" for c in cases) >= 40
    assert sum(c.split == "holdout" for c in cases) >= 10
    documents = {d.info.document_id for d in copilot.knowledge.documents}
    names = {t.name for t in copilot.registry.tools}
    for c in cases:
        assert set(c.expect.tools) <= names, c.id
        assert set(c.expect.documents) <= documents, c.id
        assert {v.key for v in c.expect.values} <= set(expected), c.id
    assert all(set(r.relevant) <= documents for r in retrieval)


def test_scoring_detects_wrong_figures(copilot: Copilot) -> None:
    cases, _, expected = load_cases(CASES)
    case = next(c for c in cases if c.id == "flight-analytics-02")
    response = copilot.ask(case.question)
    assert all(c.passed for c in check_case(case, response, expected, copilot))
    wrong = case.model_copy(deep=True)
    wrong.expect.values = [
        ExpectedValue(key="all.cancelled_pct", metric="cancelled_pct", decimals=2)
    ]
    checks = check_case(wrong, response, {"all.cancelled_pct": 9.9}, copilot)
    assert [c.check for c in checks if not c.passed] == ["numerical"]


def test_offline_evaluation_and_report(copilot: Copilot, tmp_path: Path) -> None:
    """Small run with the test embedder. The published scores come from the evaluate command."""
    cases, retrieval, expected = load_cases(CASES)
    chosen = [c for c in cases if c.category in ("airport-comparison", "prompt-injection")]
    report = evaluate(copilot, chosen, retrieval[:3], expected)
    assert report.evaluation == "offline"
    assert any("live LLM evaluation was not executed" in n for n in report.notes)
    json_path, csv_path = write_report(report, tmp_path)
    assert EvaluationReport.model_validate_json(json_path.read_text("utf-8")) == report
    with csv_path.open(encoding="utf-8") as handle:
        assert len(list(csv.DictReader(handle))) == len(chosen)


def test_published_report_matches_the_cases() -> None:
    cases, retrieval, _ = load_cases(CASES)
    path = PROJECT_ROOT / "evaluations" / "results" / "offline.json"
    report = EvaluationReport.model_validate_json(path.read_text("utf-8"))
    assert [c.id for c in report.cases] == [c.id for c in cases]
    assert all(r.queries == len(retrieval) for r in report.retrieval)
