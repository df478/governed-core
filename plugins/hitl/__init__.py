"""Optional human review plugin. A pack turns it on with a `hitl:` block in config.yaml."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from core.types import Result, result_to_dict
from plugins.hitl.config import HitlConfig, HitlConfigError, Route
from plugins.hitl.queue import ReviewQueue
from plugins.hitl.store import MemoryTicketStore, SqliteTicketStore, TicketStore
from plugins.hitl.types import (
    AlreadyDecided,
    BadDecision,
    Conflict,
    Event,
    NotAllowed,
    QueueError,
    Ticket,
    TicketState,
    UnknownTicket,
)

__all__ = [
    "ReviewQueue",
    "HitlConfig",
    "HitlConfigError",
    "Route",
    "MemoryTicketStore",
    "SqliteTicketStore",
    "TicketStore",
    "Ticket",
    "TicketState",
    "Event",
    "QueueError",
    "UnknownTicket",
    "AlreadyDecided",
    "NotAllowed",
    "BadDecision",
    "Conflict",
    "build_hitl",
    "review",
]


def build_hitl(
    raw_cfg: Any, root: Path, resolve: Callable[[str], Any], clock: Callable[[], float] = time.time
) -> ReviewQueue:
    cfg = HitlConfig.from_dict(raw_cfg)
    if cfg.store == "memory":
        store: TicketStore = MemoryTicketStore()
    elif cfg.store.startswith("sqlite:"):
        path = cfg.store[len("sqlite:") :]
        store = SqliteTicketStore(path if path == ":memory:" or Path(path).is_absolute() else str(root / path))
    elif "." in cfg.store:
        store = resolve(cfg.store)()
    else:
        raise HitlConfigError(f"unknown store: {cfg.store!r}")
    return ReviewQueue(cfg, store, clock)


def review(gov: Any, ticket_id: str, approver: str, action: str, text: str | None = None, reason: str | None = None) -> Result:
    """Decide a ticket, continue the held run, and store the outcome on the ticket.

    Known limit: if the process dies after the tool ran but before the result is stored,
    the decision stays recorded and the ticket has no result. The tool is not run twice by the queue.
    """
    queue: ReviewQueue = gov.pack.services["hitl"]
    decision = queue.decide(ticket_id, approver, action, text, reason)
    result = gov.resume(queue.resume_snapshot(ticket_id), decision)
    queue.attach_result(ticket_id, result_to_dict(result))
    return result
