"""FastAPI application."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated, Literal, cast

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from aviation_copilot import __version__
from aviation_copilot.agent.service import Copilot
from aviation_copilot.analytics.database import QueryTimeoutError
from aviation_copilot.analytics.flights import FlightFilter, UnknownCodeError
from aviation_copilot.api import views
from aviation_copilot.api.middleware import RequestGuard
from aviation_copilot.api.schemas import (
    ChatRequest,
    DatasetInfo,
    DocumentDetail,
    DocumentSummary,
    ErrorResponse,
    FlightOverview,
    GraphInfo,
    HealthResponse,
    LiveRunRequest,
    ReportTemplateInfo,
    RowsResponse,
    ScenarioListResponse,
    ScenarioResponse,
    SearchRequest,
    StatusResponse,
    ToolInfo,
    TracesResponse,
)
from aviation_copilot.config import PROJECT_ROOT, Settings, get_settings
from aviation_copilot.evaluation.models import EvaluationReport
from aviation_copilot.integrations.optimization import LiveRunSummary, OptimizationApiError
from aviation_copilot.reports.builder import ReportInput, report_markdown
from aviation_copilot.retrieval.documents import DocumentError
from aviation_copilot.retrieval.knowledge_base import SearchResult
from aviation_copilot.schemas import AnalyticalReport, CopilotResponse, NodeExecution
from aviation_copilot.tools.registry import ToolInputError

logger = logging.getLogger(__name__)
RESULTS_DIR = PROJECT_ROOT / "evaluations" / "results"
ERRORS: dict[int | str, dict[str, object]] = {
    code: {"model": ErrorResponse} for code in (403, 404, 413, 422, 429, 503)
}


def get_copilot(request: Request) -> Copilot:
    return cast(Copilot, request.app.state.copilot)


CopilotDep = Annotated[Copilot, Depends(get_copilot)]


def create_app(settings: Settings | None = None, copilot: Copilot | None = None) -> FastAPI:
    settings = settings or (copilot.settings if copilot else get_settings())
    slots = BoundedSemaphore(settings.max_concurrent_chats)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.copilot = copilot or Copilot(settings)
        yield

    app = FastAPI(
        title="Aviation AI Copilot API",
        version=__version__,
        description="Evidence-grounded aviation analytics. Research prototype, not certified for "
        "operational, dispatch, air traffic or safety use.",
        lifespan=lifespan,
        responses=ERRORS,
    )
    app.add_middleware(
        RequestGuard,
        origins=settings.cors_origin_list,
        max_bytes=settings.max_request_bytes,
        max_upload_bytes=settings.max_upload_bytes,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )
    # Rejects foreign Host headers, which blocks DNS rebinding against the local server.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)

    @app.exception_handler(ToolInputError)
    @app.exception_handler(UnknownCodeError)
    @app.exception_handler(DocumentError)
    def _invalid(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 422)

    @app.exception_handler(QueryTimeoutError)
    def _timeout(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 503)

    @app.exception_handler(OptimizationApiError)
    def _optimization(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 503)

    def acquire() -> None:
        if not slots.acquire(blocking=False):
            raise HTTPException(429, "Too many concurrent requests", {"Retry-After": "2"})

    @app.get("/health", tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(version=__version__)

    @app.get("/api/v1/status", tags=["system"])
    def status(c: CopilotDep) -> StatusResponse:
        return views.status(c)

    # ---- chat ----

    @app.post("/api/v1/chat", tags=["chat"])
    def chat(request: ChatRequest, c: CopilotDep) -> CopilotResponse:
        acquire()
        try:
            return c.ask(request.question, request.session_id)
        finally:
            slots.release()

    @app.post("/api/v1/chat/stream", tags=["chat"], response_class=StreamingResponse)
    def chat_stream(request: ChatRequest, c: CopilotDep) -> StreamingResponse:
        """Server-sent events: ``node`` per finished graph node, then ``response`` or ``error``.

        The answer is sent only after validation, so there is no token streaming.
        """
        acquire()

        def events() -> Iterator[str]:
            try:
                yield ": accepted\n\n"
                item: NodeExecution | CopilotResponse
                for event, item in c.stream(request.question, request.session_id):
                    yield f"event: {event}\ndata: {item.model_dump_json()}\n\n"
            except Exception:
                logger.exception("Chat stream failed")
                yield 'event: error\ndata: {"detail": "The request failed unexpectedly"}\n\n'
            finally:
                slots.release()

        # Started here, so that ``finally`` runs even if the client is gone before the first event.
        stream = events()
        next(stream)
        return StreamingResponse(
            stream, media_type="text/event-stream", headers={"Cache-Control": "no-store"}
        )

    @app.delete("/api/v1/sessions/{session_id}", tags=["chat"], status_code=204)
    def reset_session(session_id: str, c: CopilotDep) -> Response:
        c.sessions.reset(session_id)
        return Response(status_code=204)

    # ---- agent ----

    @app.get("/api/v1/tools", tags=["agent"])
    def tools(c: CopilotDep) -> list[ToolInfo]:
        return views.tools(c)

    @app.get("/api/v1/agent/graph", tags=["agent"])
    def graph(c: CopilotDep) -> GraphInfo:
        return views.graph(c)

    @app.get("/api/v1/agent/traces", tags=["agent"])
    def traces(c: CopilotDep) -> TracesResponse:
        """Recent executions, without questions, answers or session ids."""
        return TracesResponse(traces=c.traces())

    @app.get("/api/v1/evaluations", tags=["agent"])
    def evaluations() -> list[EvaluationReport]:
        return load_evaluations()

    # ---- data ----

    @app.get("/api/v1/datasets", tags=["data"])
    def datasets(c: CopilotDep) -> list[DatasetInfo]:
        return views.datasets(c)

    @app.get("/api/v1/flights/overview", tags=["data"])
    def overview(c: CopilotDep, f: Annotated[FlightFilter, Query()]) -> FlightOverview:
        return views.overview(c, f)

    @app.get("/api/v1/flights", tags=["data"])
    def flights(
        c: CopilotDep,
        airline: Annotated[str | None, Query(max_length=3)] = None,
        origin: Annotated[str | None, Query(max_length=3)] = None,
        destination: Annotated[str | None, Query(max_length=3)] = None,
        start_date: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
        end_date: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
        flight_number: Annotated[int | None, Query(ge=1, le=9999)] = None,
        status: Literal["any", "late", "cancelled", "diverted"] = "any",
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    ) -> RowsResponse:
        try:
            f = FlightFilter.model_validate(
                {
                    "airline": airline,
                    "origin": origin,
                    "destination": destination,
                    "start_date": start_date,
                    "end_date": end_date,
                }
            )
        except ValueError as error:
            raise HTTPException(422, "Invalid filter values") from error
        rows, total = c.flights.rows(
            f, status=status, flight_number=flight_number, limit=limit, offset=offset
        )
        return RowsResponse(rows=rows, total=total, limit=limit, offset=offset)

    # ---- knowledge ----

    @app.get("/api/v1/knowledge/documents", tags=["knowledge"])
    def documents(c: CopilotDep) -> list[DocumentSummary]:
        return views.documents(c)

    @app.get("/api/v1/knowledge/documents/{document_id}", tags=["knowledge"])
    def document(document_id: str, c: CopilotDep) -> DocumentDetail:
        found = c.knowledge.document(document_id)
        if found is None:
            raise HTTPException(404, "Unknown document")
        return DocumentDetail(info=found.info, chunks=found.chunks)

    @app.post("/api/v1/knowledge/search", tags=["knowledge"])
    def search(request: SearchRequest, c: CopilotDep) -> SearchResult:
        return c.knowledge.search(request.query, request.top_k, request.category, request.mode)

    @app.post("/api/v1/knowledge/documents", tags=["knowledge"], status_code=201)
    def ingest(
        c: CopilotDep,
        file: Annotated[UploadFile, File(description="TXT, Markdown or PDF")],
        title: Annotated[str | None, Form(max_length=200)] = None,
    ) -> DocumentDetail:
        if not c.settings.enable_ingestion:
            raise HTTPException(403, "Document ingestion is disabled")
        content = file.file.read(c.settings.max_upload_bytes + 1)
        if len(content) > c.settings.max_upload_bytes:
            raise HTTPException(413, "The file is too large")
        added = c.knowledge.add_user_document(Path(file.filename or "").name, content, title)
        return DocumentDetail(info=added.info, chunks=added.chunks)

    @app.delete("/api/v1/knowledge/documents/{document_id}", tags=["knowledge"], status_code=204)
    def remove_document(document_id: str, c: CopilotDep) -> Response:
        if not c.knowledge.remove_user_document(document_id):
            raise HTTPException(404, "Unknown user document")
        return Response(status_code=204)

    # ---- optimization ----

    @app.get("/api/v1/optimization/scenarios", tags=["optimization"])
    def scenarios(c: CopilotDep) -> ScenarioListResponse:
        return views.scenarios(c)

    @app.get("/api/v1/optimization/scenarios/{scenario_id}", tags=["optimization"])
    def scenario(scenario_id: str, c: CopilotDep) -> ScenarioResponse:
        found = views.scenario(c, scenario_id)
        if found is None:
            raise HTTPException(404, "Unknown scenario")
        return found

    @app.post("/api/v1/optimization/scenarios/{scenario_id}/run", tags=["optimization"])
    def run_live(scenario_id: str, request: LiveRunRequest, c: CopilotDep) -> LiveRunSummary:
        """Run one known scenario on the configured optimization service after confirmation."""
        if c.optimization_api is None:
            raise HTTPException(503, "No optimization API is configured")
        if c.optimization.get(scenario_id) is None:
            raise HTTPException(404, "Unknown scenario")
        if not request.confirm:
            raise HTTPException(
                422,
                "Confirmation required: the solver may run for up to "
                f"{c.settings.optimization_time_limit_seconds:g} s. Send confirm=true.",
            )
        return c.optimization_api.optimize(scenario_id)

    # ---- reports ----

    @app.get("/api/v1/reports/templates", tags=["reports"])
    def templates() -> list[ReportTemplateInfo]:
        return views.report_templates()

    @app.post("/api/v1/reports", tags=["reports"], response_model=AnalyticalReport)
    def report(
        request: ReportInput,
        c: CopilotDep,
        export: Annotated[Literal["json", "markdown"], Query(alias="format")] = "json",
    ) -> AnalyticalReport | Response:
        built = c.reports.build(request)
        if export == "markdown":
            return Response(report_markdown(built), media_type="text/markdown; charset=utf-8")
        return built

    return app


def load_evaluations() -> list[EvaluationReport]:
    reports = []
    for path in sorted(RESULTS_DIR.glob("*.json")):
        try:
            reports.append(EvaluationReport.model_validate_json(path.read_text("utf-8")))
        except (OSError, ValueError):
            logger.warning("Skipping unreadable evaluation report %s", path.name)
    return reports
