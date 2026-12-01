"""Conversation memory (R1). In memory, per user, last 6 turns, PII-redacted.

A step reads it as the pack service ``threads`` by ``ctx.ctx.request.meta["thread_id"]``.
The history is never the request input, so guardrails and the audit see each message once.
"""
from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from core.guardrails import redact_pii

MAX_TURNS = 6
MAX_THREADS_PER_USER = 50


class NotFound(Exception):
    """Missing or not yours: the same error, so a caller cannot tell which."""


@dataclass
class Turn:
    role: str  # "user" or "assistant"
    text: str
    at: float
    kind: str = "message"  # assistant turns: steps, ticket_draft, status, ticket_opened
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class Thread:
    id: str
    owner: str
    created_at: float
    turns: deque = field(default_factory=lambda: deque(maxlen=MAX_TURNS))
    drafts: dict[str, dict] = field(default_factory=dict)  # draft_id -> ticket draft fields


class ThreadStore:
    def __init__(self, clock: Callable[[], float] = time.time):
        self.clock = clock
        self._threads: dict[str, Thread] = {}
        self._lock = threading.Lock()

    def create(self, owner: str) -> Thread:
        with self._lock:
            mine = sorted((t for t in self._threads.values() if t.owner == owner), key=lambda t: t.created_at)
            for old in mine[: max(0, len(mine) - MAX_THREADS_PER_USER + 1)]:
                del self._threads[old.id]  # keep memory bounded
            t = Thread(uuid.uuid4().hex, owner, self.clock())
            self._threads[t.id] = t
            return t

    def get(self, thread_id: str, owner: str) -> Thread:
        with self._lock:
            t = self._threads.get(thread_id or "")
        if t is None or t.owner != owner:
            raise NotFound(thread_id)
        return t

    def get_or_create(self, thread_id: str | None, owner: str) -> Thread:
        return self.get(thread_id, owner) if thread_id else self.create(owner)

    def add(self, thread_id: str, owner: str, role: str, text: str, kind: str = "message", data: dict | None = None) -> Turn:
        t = self.get(thread_id, owner)
        turn = Turn(role, redact_pii(text or ""), self.clock(), kind, data or {})
        with self._lock:
            t.turns.append(turn)
        return turn

    def history(self, thread_id: str, owner: str, last: int = MAX_TURNS) -> list[Turn]:
        t = self.get(thread_id, owner)
        with self._lock:
            return list(t.turns)[-last:]

    def history_text(self, thread_id: str, owner: str) -> str:
        lines = [f"{'User' if x.role == 'user' else 'Assistant'}: {x.text}" for x in self.history(thread_id, owner)]
        return "\n".join(lines) if lines else "(none)"

    def last_user_text(self, thread_id: str, owner: str) -> str:
        for x in reversed(self.history(thread_id, owner)):
            if x.role == "user":
                return x.text
        return ""

    def steps_tried(self, thread_id: str, owner: str) -> list[str]:
        """Steps the assistant already gave in this thread (for the ticket draft)."""
        out: list[str] = []
        for x in self.history(thread_id, owner):
            if x.role == "assistant" and x.kind == "steps":
                out += [s for s in x.data.get("steps", []) if s not in out]
        return out[:8]

    def save_draft(self, thread_id: str, owner: str, draft: dict) -> str:
        t = self.get(thread_id, owner)
        did = "D-" + uuid.uuid4().hex[:8]
        with self._lock:
            t.drafts[did] = dict(draft)
            while len(t.drafts) > 10:
                t.drafts.pop(next(iter(t.drafts)))
        return did

    def take_draft(self, thread_id: str, owner: str, draft_id: str) -> dict:
        """A draft can be opened once."""
        t = self.get(thread_id, owner)
        with self._lock:
            d = t.drafts.pop(draft_id, None)
        if d is None:
            raise NotFound(draft_id)
        return d

    def update_draft(self, thread_id: str, owner: str, draft_id: str, changes: dict) -> dict:
        """The person may edit fields before opening. The caller validates the result."""
        t = self.get(thread_id, owner)
        with self._lock:
            if draft_id not in t.drafts:
                raise NotFound(draft_id)
            t.drafts[draft_id] = {**t.drafts[draft_id], **changes}
            return dict(t.drafts[draft_id])

    def peek_draft(self, thread_id: str, owner: str, draft_id: str) -> dict:
        t = self.get(thread_id, owner)
        with self._lock:
            d = t.drafts.get(draft_id)
        if d is None:
            raise NotFound(draft_id)
        return dict(d)

    def view(self, thread_id: str, owner: str) -> dict[str, Any]:
        t = self.get(thread_id, owner)
        with self._lock:
            return {"thread_id": t.id, "turns": [x.__dict__ for x in t.turns]}
