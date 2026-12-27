"""Shared fixtures. No test calls a hosted model or downloads one."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from aviation_copilot.agent.service import Copilot
from aviation_copilot.config import PROJECT_ROOT, Settings
from aviation_copilot.providers.base import LLMResult, Message, ToolCall, ToolDefinition
from aviation_copilot.retrieval.embeddings import HashingEmbedder
from pydantic import BaseModel


@pytest.fixture(autouse=True)
def _no_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "LLM_PROVIDER",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A private copy, so that ingestion and caches never touch the project's data."""
    target = tmp_path_factory.mktemp("data")
    for name in ("samples", "knowledge"):
        shutil.copytree(PROJECT_ROOT / "data" / name, target / name)
    return target


@pytest.fixture(scope="session")
def settings(data_dir: Path) -> Settings:
    # The hashing embedder yields lower similarities than the real model.
    return Settings(_env_file=None, data_dir=data_dir, retrieval_min_similarity=0.2)


@pytest.fixture(scope="session")
def copilot(settings: Settings) -> Iterator[Copilot]:
    instance = Copilot(settings, embedder=HashingEmbedder())
    yield instance
    instance.database.close()


@pytest.fixture(scope="session")
def frame() -> pd.DataFrame:
    """The raw flight records, for independent reference calculations."""
    return pd.read_parquet(PROJECT_ROOT / "data" / "samples" / "flights.parquet")


Reply = LLMResult | Exception | dict[str, Any] | list[ToolCall] | str


class MockProvider:
    """Scripted stand-in for a model. It checks the plumbing, not the quality of any real model."""

    name = "mock"
    model = "mock-model"

    def __init__(self, replies: Sequence[Reply]):
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []

    def generate(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        tools: Sequence[ToolDefinition] = (),
        output_schema: type[BaseModel] | None = None,
        timeout: float | None = None,
    ) -> LLMResult:
        self.requests.append(
            {"system": system, "messages": list(messages), "tools": tools, "schema": output_schema}
        )
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, LLMResult):
            return reply
        if isinstance(reply, list):
            return LLMResult("", tuple(reply), 100, 10)
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return LLMResult(text, (), 100, 10)


@pytest.fixture(scope="session")
def live(settings: Settings) -> Callable[..., tuple[Copilot, MockProvider]]:
    def build(*replies: Reply, **overrides: Any) -> tuple[Copilot, MockProvider]:
        provider = MockProvider(replies)
        changed = settings.model_copy(update=overrides)
        return Copilot(changed, provider=provider, embedder=HashingEmbedder()), provider

    return build
