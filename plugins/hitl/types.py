"""Human review types. Generic words only."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from core.types import Decision


class TicketState(str, Enum):
    OPEN = "open"
    ESCALATED = "escalated"
    OVERDUE = "overdue"
    DECIDED = "decided"


class QueueError(Exception):
    pass


class UnknownTicket(QueueError):
    pass


class AlreadyDecided(QueueError):
    pass


class NotAllowed(QueueError):
    """``args[0]`` is the reason: self_approval, not_an_approver, not_a_party."""


class BadDecision(QueueError):
    pass


class Conflict(QueueError):
    """The stored ticket changed since it was read."""


@dataclass(frozen=True)
class Event:
    event: str  # created | escalated | overdue | decided | result_attached
    ticket_id: str
    request_id: str
    at: float
    actor: str = "system"
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class Ticket:
    id: str
    request_id: str
    requester: str
    requester_role: str
    kind: str  # "step" | "tool"
    reason: str
    view: dict[str, Any]
    snapshot: dict[str, Any]
    approvers: tuple[str, ...]
    backups: tuple[str, ...]
    created_at: float
    due_at: float
    backup_due_at: float
    state: TicketState = TicketState.OPEN
    decision: Decision | None = None
    result: dict[str, Any] | None = None
    history: list[Event] = field(default_factory=list)
    version: int = 0

    def assigned(self) -> tuple[str, ...]:
        if self.state is TicketState.OPEN:
            return self.approvers
        return tuple(dict.fromkeys(self.backups + self.approvers))


def ticket_to_json(t: Ticket) -> str:
    d = asdict(t)
    d["state"] = t.state.value
    return json.dumps(d, sort_keys=True, default=str)


def ticket_from_json(raw: str) -> Ticket:
    d = json.loads(raw)
    d["state"] = TicketState(d["state"])
    d["approvers"] = tuple(d["approvers"])
    d["backups"] = tuple(d["backups"])
    d["decision"] = Decision(**d["decision"]) if d["decision"] else None
    d["history"] = [Event(**e) for e in d["history"]]
    return Ticket(**d)
