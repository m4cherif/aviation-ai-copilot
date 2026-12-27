"""HTTP API: endpoints, validation, limits, origins and streaming."""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
from aviation_copilot.agent.service import Copilot
from aviation_copilot.api.main import create_app
from aviation_copilot.config import PROJECT_ROOT, Settings
from aviation_copilot.integrations.optimization import OptimizationApiError
from aviation_copilot.schemas import AnalyticalReport, CopilotResponse
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(copilot: Copilot) -> Iterator[TestClient]:
    with TestClient(create_app(copilot=copilot), base_url="http://localhost") as c:
        yield c


def test_default_host_is_local() -> None:
    assert Settings(_env_file=None).api_host == "127.0.0.1"


@pytest.mark.parametrize(
    "path",
    [
        "/health", "/openapi.json", "/api/v1/status", "/api/v1/tools", "/api/v1/datasets",
        "/api/v1/agent/graph", "/api/v1/agent/traces", "/api/v1/evaluations",
        "/api/v1/flights/overview?airline=UA", "/api/v1/flights?origin=ORD&status=late",
        "/api/v1/knowledge/documents", "/api/v1/knowledge/documents/delay-causes",
        "/api/v1/optimization/scenarios", "/api/v1/optimization/scenarios/combined_severe",
        "/api/v1/reports/templates",
    ],
)  # fmt: skip
def test_get_endpoints(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 200, response.text
    assert response.json()


def test_exported_schema_is_current(client: TestClient) -> None:
    """The frontend types are generated from this file; scripts/export_demo.py rewrites it."""
    path = PROJECT_ROOT / "frontend" / "openapi.json"
    assert client.get("/openapi.json").json() == json.loads(path.read_text("utf-8"))


def test_status_never_contains_credentials(client: TestClient) -> None:
    body = client.get("/api/v1/status").text.lower()
    assert '"mode":"offline"' in body
    assert "key" not in body


def test_chat_and_session_reset(client: TestClient) -> None:
    first = client.post("/api/v1/chat", json={"question": "Compare Chicago and Denver."})
    r = CopilotResponse.model_validate(first.json())
    body = {"question": "What about Seattle?", "session_id": r.session_id}
    assert client.post("/api/v1/chat", json=body).json()["session_id"] == r.session_id
    assert client.delete(f"/api/v1/sessions/{r.session_id}").status_code == 204
    assert client.post("/api/v1/chat", json=body).json()["session_id"] != r.session_id


def test_stream_reports_nodes_then_response(client: TestClient) -> None:
    text = client.post("/api/v1/chat/stream", json={"question": "What is block time?"}).text
    events = [
        dict(line.split(": ", 1) for line in block.splitlines())
        for block in text.strip().split("\n\n")
        if not block.startswith(":")
    ]
    assert [e["event"] for e in events[:-1]] == ["node"] * (len(events) - 1)
    assert events[-1]["event"] == "response"
    CopilotResponse.model_validate(json.loads(events[-1]["data"]))


def test_concurrency_limit_and_release(copilot: Copilot, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(copilot.settings.model_copy(update={"max_concurrent_chats": 1}), copilot)
    statuses = []
    with TestClient(app, base_url="http://localhost") as c:
        original = copilot.ask

        def nested(question: str, session_id: str | None = None) -> CopilotResponse:
            statuses.append(
                c.post("/api/v1/chat/stream", json={"question": "hi there"}).status_code
            )
            return original(question, session_id)

        monkeypatch.setattr(copilot, "ask", nested)
        assert c.post("/api/v1/chat", json={"question": "What is block time?"}).status_code == 200
        assert statuses == [429]
        monkeypatch.undo()
        for _ in range(3):
            ok = c.post("/api/v1/chat/stream", json={"question": "What is block time?"})
            assert ok.status_code == 200


@pytest.mark.parametrize(
    ("method", "path", "body", "status"),
    [
        ("POST", "/api/v1/chat", {}, 422),
        ("POST", "/api/v1/chat", {"question": "x", "extra": 1}, 422),
        ("POST", "/api/v1/chat", {"question": "x", "session_id": "../etc"}, 422),
        ("POST", "/api/v1/chat", {"question": "x" * 70_000}, 413),
        ("POST", "/api/v1/knowledge/search", {"query": "x", "top_k": 999}, 422),
        ("POST", "/api/v1/reports", {"report_type": "unknown"}, 422),
        ("POST", "/api/v1/reports", {"report_type": "delay_analysis", "airports": ["JFK"]}, 422),
        ("GET", "/api/v1/flights?origin=JFK", None, 422),
        ("GET", "/api/v1/flights?limit=5000", None, 422),
        ("GET", "/api/v1/flights?start_date=2026-02-31", None, 422),
        ("GET", "/api/v1/flights/overview?origin=JFK", None, 422),
        ("GET", "/api/v1/optimization/scenarios/unknown", None, 404),
        ("GET", "/api/v1/knowledge/documents/unknown", None, 404),
        ("DELETE", "/api/v1/knowledge/documents/delay-causes", None, 404),
        ("POST", "/api/v1/optimization/scenarios/normal/run", {"confirm": True}, 503),
    ],
)
def test_errors(client: TestClient, method: str, path: str, body: object, status: int) -> None:
    response = client.request(method, path, json=body)
    assert response.status_code == status, response.text
    assert response.json()["detail"]


def test_foreign_origin_and_host_are_rejected(client: TestClient) -> None:
    body = {"question": "What is block time?"}
    foreign = client.post("/api/v1/chat", json=body, headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403
    own = client.post("/api/v1/chat", json=body, headers={"Origin": "http://localhost:3000"})
    assert own.status_code == 200
    assert own.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert client.get("/health", headers={"Host": "evil.example"}).status_code == 400


def test_report_export(client: TestClient) -> None:
    body = {"report_type": "optimization_comparison"}
    AnalyticalReport.model_validate(client.post("/api/v1/reports", json=body).json())
    text = client.post("/api/v1/reports?format=markdown", json=body)
    assert text.headers["content-type"].startswith("text/markdown")
    assert text.text.startswith("# ")


def test_ingestion(client: TestClient) -> None:
    file = {
        "file": (
            "../../notes.md",
            b"# Holding\n\nA holding pattern delays an arrival.",
            "text/markdown",
        )
    }
    created = client.post("/api/v1/knowledge/documents", files=file, data={"title": "Holding"})
    assert created.status_code == 201, created.text
    document_id = created.json()["info"]["document_id"]
    assert client.delete(f"/api/v1/knowledge/documents/{document_id}").status_code == 204
    bad = client.post("/api/v1/knowledge/documents", files={"file": ("a.exe", b"MZ")})
    assert bad.status_code == 422
    large = {"file": ("a.txt", b"x" * 6_000_000)}
    assert client.post("/api/v1/knowledge/documents", files=large).status_code == 413


def test_ingestion_can_be_disabled(
    copilot: Copilot, monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    off = copilot.settings.model_copy(update={"enable_ingestion": False})
    monkeypatch.setattr(copilot, "settings", off)
    response = client.post("/api/v1/knowledge/documents", files={"file": ("a.txt", b"hello")})
    assert response.status_code == 403


def test_live_run_needs_confirmation(
    copilot: Copilot, monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    calls: list[str] = []

    class Api:
        def optimize(self, scenario_id: str) -> None:
            calls.append(scenario_id)
            raise OptimizationApiError("The optimization service is not reachable")

    monkeypatch.setattr(copilot, "optimization_api", Api())
    path = "/api/v1/optimization/scenarios/normal/run"
    assert client.post(path, json={}).status_code == 422
    assert not calls
    assert client.post(path, json={"confirm": True}).status_code == 503
    assert calls == ["normal"]
    assert client.post(path.replace("normal", "nope"), json={"confirm": True}).status_code == 404
