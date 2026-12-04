"""Tickets (R4): the draft schema, the rule-based draft, the model draft, and a local store.

The store is a JSON-lines file in SUPPORT_DATA_DIR, a stand-in for a real ticket system.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from core.guardrails import redact_pii
from plugins.evals.judge import parse_json

Category = Literal["network", "access", "hardware", "software", "account", "other"]
Priority = Literal["P1", "P2", "P3", "P4"]
PRIORITIES = ("P1", "P2", "P3", "P4")


class TicketDraft(BaseModel):
    title: str = Field(min_length=5, max_length=90)
    category: Category
    priority: Priority
    summary: str = Field(min_length=10, max_length=800)
    steps_tried: list[str] = Field(default_factory=list, max_length=8)
    affected_system: str = Field(default="unknown", max_length=60)

    # "before": clean first, then the length limits apply to what is stored. (Found by the property
    # test: the limits ran before the clean-up, so 9 empty steps or a longer redacted text failed.)
    @field_validator("title", "summary", "affected_system", mode="before")
    @classmethod
    def _redact(cls, v: Any) -> Any:
        return redact_pii(v).strip() if isinstance(v, str) else v

    @field_validator("steps_tried", mode="before")
    @classmethod
    def _short_steps(cls, v: Any) -> Any:
        if not isinstance(v, list):
            return v
        return [redact_pii(s).strip()[:160] for s in v if isinstance(s, str) and s.strip()][:8]


SYSTEM_WORDS = [("vpn", "VPN"), ("crm", "CRM"), ("printer", "printer"), ("impresora", "printer"), ("laptop", "laptop"),
                ("mfa", "MFA"), ("password", "password portal"), ("contraseña", "password portal"), ("email", "email"),
                ("database", "database"), ("wifi", "Wi-Fi"), ("wi-fi", "Wi-Fi")]


def _system(text: str) -> str:
    low = text.lower()
    return next((name for word, name in SYSTEM_WORDS if word in low), "unknown")


def _fit(text: str, lo: int, hi: int, pad: str) -> str:
    text = " ".join(text.split())
    if len(text) < lo:
        text = (text + " " + pad).strip()
    return text[:hi]


def rule_draft(message: str, previous: str, category: str, priority: str, steps_tried: list[str]) -> TicketDraft:
    """Always valid (property-tested): the demo and the fallback when the model's JSON is bad."""
    msg = redact_pii(message or "")
    first = msg.split("\n")[0].strip() or "Support request"
    cat = category if category in Category.__args__ else "other"  # type: ignore[attr-defined]
    title = _fit(f"{cat.capitalize()}: {first}", 5, 90, "(support request)")
    body = msg if not previous or previous == msg else f"{redact_pii(previous)}\nThen: {msg}"
    summary = _fit(body, 10, 800, "- reported through the support copilot.")
    return TicketDraft(title=title, category=cat,
                       priority=priority if priority in PRIORITIES else "P3", summary=summary,
                       steps_tried=steps_tried, affected_system=_system(f"{previous} {message}"))


def model_draft(raw: str, rules: TicketDraft) -> TicketDraft:
    """Validate the model's JSON. Raises ValueError when it is not a valid draft.
    An outage (P1 from the rules) is never downgraded by a model."""
    try:
        d = TicketDraft.model_validate(parse_json(raw))
    except ValidationError as e:
        raise ValueError(f"invalid ticket draft: {e.error_count()} error(s)") from e
    if rules.priority == "P1" and d.priority != "P1":
        d = d.model_copy(update={"priority": "P1"})
    # Steps tried are facts from the thread, never the model's guess: the model rewrote them
    # into generic steps the user was never given.
    if d.steps_tried != rules.steps_tried:
        d = d.model_copy(update={"steps_tried": rules.steps_tried})
    # When the model gives up on the system but the rules found it in the chat, keep the rules' answer.
    if d.affected_system.strip().lower() in ("", "unknown") and rules.affected_system != "unknown":
        d = d.model_copy(update={"affected_system": rules.affected_system})
    return d


def draft_with_model(ask: Callable[[], str], rules: TicketDraft, tries: int = 2) -> tuple[TicketDraft, str]:
    """Ask the model for JSON, retry once, then fall back to the rules. Returns (draft, source)."""
    for _ in range(tries):
        try:
            return model_draft(ask(), rules), "model"
        except ValueError:
            continue
    return rules, "rules"


# -- store ---------------------------------------------------------------------------------------


def data_dir() -> Path:
    return Path(os.environ.get("SUPPORT_DATA_DIR") or Path(__file__).resolve().parent.parent / "data")


class TicketStore:
    """Append-only JSON lines. Read on every list call: fine for a demo, not for production."""

    _lock = threading.Lock()
    clock: Callable[[], float] = time.time  # the server sets its own clock (demo: time can move forward)

    @staticmethod
    def path() -> Path:
        return data_dir() / "tickets.jsonl"

    @classmethod
    def add(cls, draft: dict, requester: str, requester_role: str, thread_id: str, clock: Callable[[], float] | None = None) -> dict:
        d = TicketDraft.model_validate(draft)
        row = {"id": "TCK-" + uuid.uuid4().hex[:6].upper(), "status": "open", "requester": requester,
               "requester_role": requester_role, "thread_id": thread_id, "created_at": (clock or cls.clock)(), **d.model_dump()}
        with cls._lock:
            cls.path().parent.mkdir(parents=True, exist_ok=True)
            with open(cls.path(), "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        return row

    @classmethod
    def all(cls) -> list[dict[str, Any]]:
        p = cls.path()
        if not p.exists():
            return []
        with cls._lock:
            return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    @classmethod
    def mine(cls, user: str) -> list[dict[str, Any]]:
        return sorted((t for t in cls.all() if t["requester"] == user), key=lambda t: -t["created_at"])

    @classmethod
    def queue(cls) -> list[dict[str, Any]]:
        return sorted(cls.all(), key=lambda t: (PRIORITIES.index(t["priority"]), t["created_at"]))
