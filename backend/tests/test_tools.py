"""Tool registry, tool schemas, execution, reports and the optimization integration."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import httpx
import pytest
from aviation_copilot.agent.service import Copilot
from aviation_copilot.config import PROJECT_ROOT
from aviation_copilot.evidence.validation import check_charts, check_metrics, check_tables
from aviation_copilot.integrations.optimization import (
    OptimizationApiClient,
    OptimizationApiError,
    OptimizationDataError,
    OptimizationStore,
)
from aviation_copilot.reports.builder import TEMPLATES, ReportInput, report_markdown, table_csv
from aviation_copilot.schemas import AnalyticalReport, Column, Table

CALLS: dict[str, dict[str, Any]] = {
    "get_flight_summary": {"airport": "DEN"},
    "get_flight_details": {"flight_number": 1175},
    "analyze_departure_delays": {"group_by": "hour"},
    "analyze_arrival_delays": {"group_by": "month"},
    "analyze_delay_causes": {},
    "analyze_route_performance": {"origin": "ORD", "destination": "LAX"},
    "compare_airports": {"airports": ["ORD", "DEN"]},
    "compare_airlines": {"airlines": ["UA", "WN"]},
    "get_cancellation_statistics": {"group_by": "month"},
    "get_delay_distribution": {"kind": "arrival"},
    "get_operational_trends": {},
    "list_optimization_scenarios": {},
    "get_optimization_results": {"scenario_id": "combined_moderate"},
    "compare_baseline_optimized": {"metric": "operational_cost"},
    "explain_optimization_tradeoffs": {"scenario_id": "combined_severe"},
    "search_aviation_knowledge": {"query": "reactionary delay"},
    "generate_analytical_report": {"report_type": "executive_summary"},
}


def test_registry_is_covered_by_these_tests(copilot: Copilot) -> None:
    names = {t.name for t in copilot.registry.tools}
    assert len(names) >= 16
    assert names == set(CALLS)


@pytest.mark.parametrize("name", CALLS)
def test_tool_returns_valid_traceable_output(copilot: Copilot, name: str) -> None:
    execution, output = copilot.registry.execute(name, CALLS[name])
    assert output is not None, execution.message
    assert execution.status in ("ok", "no_data")
    assert output.provenance
    assert (
        copilot.registry.get(name).output_model.model_validate_json(output.model_dump_json())
        == output
    )
    issues = [
        *check_metrics(output.metrics),
        *check_tables(output.tables),
        *check_charts(output.charts),
    ]
    assert not issues


def test_tool_schemas_are_closed_objects(copilot: Copilot) -> None:
    for tool in copilot.registry.tools:
        schema = tool.input_schema()
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert tool.description


@pytest.mark.parametrize(
    ("name", "arguments", "status"),
    [
        ("run_shell", {"command": "dir"}, "rejected"),
        ("get_flight_summary", {"sql": "SELECT 1"}, "invalid_arguments"),
        ("get_flight_summary", {"airport": "JFK"}, "invalid_arguments"),
        ("get_flight_details", {"flight_number": 1, "limit": 100_000}, "invalid_arguments"),
        ("get_flight_summary", {"start_date": "yesterday"}, "invalid_arguments"),
        ("get_optimization_results", {"scenario_id": "../../secrets"}, "invalid_arguments"),
        ("get_flight_summary", {"start_date": "2019-01-01", "end_date": "2019-12-31"}, "no_data"),
    ],
)
def test_bad_calls_are_reported_not_raised(
    copilot: Copilot, name: str, arguments: dict[str, Any], status: str
) -> None:
    execution, _ = copilot.registry.execute(name, arguments)
    assert execution.status == status


def test_tool_crash_does_not_leak_details(
    copilot: Copilot, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: Any, **__: Any) -> Any:
        raise RuntimeError("secret path C:/private")

    monkeypatch.setattr(copilot.flights, "overall", fail)
    execution, output = copilot.registry.execute("get_flight_summary", {})
    assert (execution.status, output) == ("error", None)
    assert "private" not in (execution.message or "")


# ---- optimization integration ----


def test_imported_results_are_the_published_ones(copilot: Copilot) -> None:
    raw = json.loads((PROJECT_ROOT / "data/samples/optimization/results.json").read_text("utf-8"))
    assert len(copilot.optimization.entries) == len(raw["entries"]) == 16
    entry = copilot.optimization.get("combined_moderate")
    assert entry is not None
    assert entry.optimized_stats.status == "FEASIBLE"
    cost = entry.metric("operational_cost")
    assert (cost.baseline, cost.optimized) == (24_134.4, 11_706.5)


def test_feasible_is_never_called_optimal(copilot: Copilot) -> None:
    for entry in copilot.optimization.entries:
        _, output = copilot.registry.execute(
            "get_optimization_results", {"scenario_id": entry.scenario_id}
        )
        assert output is not None
        text = " ".join([output.summary, *output.findings, *output.limitations])
        assert "hypothetical" in text.lower()
        if entry.optimized_stats.status == "FEASIBLE":
            assert "not proven optimal" in text


def test_inconsistent_export_is_rejected(tmp_path: Path) -> None:
    target = tmp_path / "optimization"
    shutil.copytree(PROJECT_ROOT / "data/samples/optimization", target)
    raw = json.loads((target / "results.json").read_text("utf-8"))
    raw["entries"][0]["comparison"][0]["optimized"] = 1.0
    (target / "results.json").write_text(json.dumps(raw), "utf-8")
    with pytest.raises(OptimizationDataError):
        OptimizationStore.load(target)


def _client(handler: Any) -> OptimizationApiClient:
    return OptimizationApiClient("http://solver.test", 5, httpx.MockTransport(handler))


def test_live_api_client_with_mock_transport() -> None:
    raw = json.loads((PROJECT_ROOT / "data/samples/optimization/results.json").read_text("utf-8"))
    entry = raw["entries"][0]
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        body = {"optimized": {"stats": entry["optimized_stats"]}, "comparison": entry["comparison"]}
        return httpx.Response(200, json=body)

    result = _client(handler).optimize(entry["scenario_id"])
    assert result.status == entry["optimized_stats"]["status"]
    assert seen[0]["solver"]["time_limit_seconds"] == 5


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(429), "running"),
        (httpx.Response(500), "HTTP 500"),
        (httpx.Response(200, text="<html>"), "invalid JSON"),
        (httpx.Response(200, json={"unexpected": 1}), "unexpected schema"),
        (httpx.ConnectError("refused"), "not reachable"),
        (httpx.ReadTimeout("slow"), "timed out"),
    ],
)
def test_live_api_failures_are_graceful(response: Any, message: str) -> None:
    def handler(_: httpx.Request) -> Any:
        if isinstance(response, Exception):
            raise response
        return response

    with pytest.raises(OptimizationApiError, match=message):
        _client(handler).optimize("normal")


# ---- reports ----


@pytest.mark.parametrize("report_type", TEMPLATES)
def test_every_report_is_complete_and_cited(copilot: Copilot, report_type: Any) -> None:
    report = copilot.reports.build(ReportInput(report_type=report_type))
    ids = {s.evidence_id for s in report.sections}
    assert report.sections
    assert report.key_findings
    assert report.limitations
    assert report.provenance
    assert all(set(f.evidence_ids) <= ids for f in report.key_findings)
    assert AnalyticalReport.model_validate_json(report.model_dump_json()) == report
    text = report_markdown(report)
    assert text.startswith(f"# {report.title}")
    assert "## Limitations" in text


def test_csv_neutralises_formulas() -> None:
    table = Table(
        id="t",
        title="T",
        columns=[Column(key="a", label="A"), Column(key="b", label="B", numeric=True)],
        rows=[{"a": "=HYPERLINK(1)", "b": -5}, {"a": "x,y", "b": None}],
    )
    lines = table_csv(table).splitlines()
    assert lines[1].startswith("'=")
    assert lines[1].endswith("-5")
    assert lines[2].startswith('"x,y"')
