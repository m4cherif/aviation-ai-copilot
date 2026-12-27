"""Session-scoped conversation memory, kept in process memory only."""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import Field

from aviation_copilot.schemas import Model

SESSION_ID = re.compile(r"^[0-9a-f]{32}$")
MAX_TURNS = 10


class PlannedCall(Model):
    name: str
    arguments: dict[str, Any] = {}


class Entities(Model):
    """Things a question refers to."""

    airports: list[str] = []
    origin: str | None = None
    destination: str | None = None
    airlines: list[str] = []
    start_date: date | None = None
    end_date: date | None = None
    scenario_ids: list[str] = []
    family: str | None = None
    severity: str | None = None
    kind: str | None = None

    @property
    def is_empty(self) -> bool:
        return self == Entities()


class Turn(Model):
    question: str
    answer: str
    calls: list[PlannedCall] = []


class SessionContext(Model):
    entities: Entities = Field(default_factory=Entities)
    last_calls: list[PlannedCall] = []
    turns: list[Turn] = []

    def remember(
        self, question: str, answer: str, entities: Entities, calls: list[PlannedCall]
    ) -> None:
        """Merge new entities over the old ones and append the turn."""
        update = {k: v for k, v in entities if v not in (None, [])}
        if entities.origin or entities.destination or entities.airports:
            for key in ("origin", "destination", "airports"):
                update.setdefault(key, getattr(entities, key))
        self.entities = self.entities.model_copy(update=update)
        if calls:
            self.last_calls = calls
        self.turns = [*self.turns, Turn(question=question, answer=answer, calls=calls)][-MAX_TURNS:]


@dataclass
class _Session:
    context: SessionContext = field(default_factory=SessionContext)
    lock: threading.Lock = field(default_factory=threading.Lock)
    used: float = field(default_factory=time.monotonic)


class SessionStore:
    """Sessions are addressed by unguessable server-generated ids and never listed."""

    def __init__(self, max_sessions: int = 200, ttl_seconds: float = 7_200):
        self._max = max_sessions
        self._ttl = ttl_seconds
        self._sessions: OrderedDict[str, _Session] = OrderedDict()
        self._lock = threading.Lock()

    def open(self, session_id: str | None) -> tuple[str, SessionContext, threading.Lock]:
        """Return an existing session, or start a new one for unknown or expired ids."""
        now = time.monotonic()
        with self._lock:
            for key in [k for k, s in self._sessions.items() if now - s.used > self._ttl]:
                del self._sessions[key]
            if session_id is None or session_id not in self._sessions:
                session_id = uuid.uuid4().hex
                self._sessions[session_id] = _Session()
                while len(self._sessions) > self._max:
                    self._sessions.popitem(last=False)
            session = self._sessions[session_id]
            session.used = now
            self._sessions.move_to_end(session_id)
            return session_id, session.context, session.lock

    def reset(self, session_id: str) -> bool:
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def __len__(self) -> int:
        return len(self._sessions)
