"""The review queue: open, decide, sweep. It never decides for anyone."""
from __future__ import annotations

import dataclasses
import json
import time
import uuid
from typing import Any, Callable

from core.types import Decision
from plugins.hitl.config import HitlConfig
from plugins.hitl.store import MemoryTicketStore, TicketStore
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

LATE_STATES = {TicketState.OPEN, TicketState.ESCALATED, TicketState.OVERDUE}
STATUS_NAMES = {
    TicketState.OPEN: "waiting_review",
    TicketState.ESCALATED: "escalated_to_backup",
    TicketState.OVERDUE: "overdue",
    TicketState.DECIDED: "decided",
}


class ReviewQueue:
    def __init__(
        self,
        cfg: HitlConfig,
        store: TicketStore | None = None,
        clock: Callable[[], float] = time.time,
        on_event: Callable[[Event], None] | None = None,
    ):
        self.cfg = cfg
        self.store = store if store is not None else MemoryTicketStore()
        self.clock = clock
        self._sinks: list[Callable[[Event], None]] = [on_event] if on_event else []
        self.event_errors = 0

    # -- events ---------------------------------------------------------------

    def set_event_sink(self, sink: Callable[[Event], None]) -> None:
        self._sinks.append(sink)

    def _emit(self, events: list[Event]) -> None:
        for ev in events:
            for sink in self._sinks:
                try:
                    sink(ev)
                except Exception:  # a broken sink must not undo a queue change (R7.3)
                    self.event_errors += 1

    # -- open -----------------------------------------------------------------

    def open(
        self,
        *,
        request_id: str,
        requester: str,
        requester_role: str,
        kind: str,
        reason: str,
        view: dict[str, Any],
        snapshot: dict[str, Any],
    ) -> str:
        route = self.cfg.route_for(reason)
        if not route.approvers:
            raise QueueError(f"no approver for reason {reason!r}")
        if kind not in ("step", "tool"):
            raise QueueError(f"bad kind: {kind!r}")
        try:
            json.dumps(view)
            json.dumps(snapshot)
        except (TypeError, ValueError) as e:
            raise QueueError(f"view and snapshot must be JSON-safe: {e}") from e
        now = self.clock()
        t = Ticket(
            id="T-" + uuid.uuid4().hex[:10],
            request_id=request_id,
            requester=requester,
            requester_role=requester_role,
            kind=kind,
            reason=reason,
            view=view,
            snapshot=snapshot,
            approvers=route.approvers,
            backups=route.backups,
            created_at=now,
            due_at=now + route.sla_s,
            backup_due_at=now + route.sla_s + route.backup_sla_s,
        )
        ev = Event("created", t.id, request_id, now, requester, {"reason": reason, "kind": kind, "due_at": t.due_at})
        t.history.append(ev)
        self.store.insert(t)
        self._emit([ev])
        return t.id

    # -- decide ---------------------------------------------------------------

    def can_decide(self, user: str, t: Ticket) -> str | None:
        """None if allowed, else the reason it is not."""
        if user == t.requester:
            return "self_approval"
        if user in t.approvers:
            return None
        if t.state in (TicketState.ESCALATED, TicketState.OVERDUE) and user in t.backups:
            return None
        return "not_an_approver"

    def decide(
        self, ticket_id: str, approver: str, action: str, text: str | None = None, reason: str | None = None
    ) -> Decision:
        t = self.store.get(ticket_id)
        if t is None:
            raise UnknownTicket(ticket_id)
        if t.state is TicketState.DECIDED:
            raise AlreadyDecided(ticket_id)
        why_not = self.can_decide(approver, t)
        if why_not:
            raise NotAllowed(why_not)
        if action not in ("approve", "correct", "reject"):
            raise BadDecision(f"unknown action: {action!r}")
        if action == "correct" and t.kind == "tool":
            raise BadDecision("a tool call cannot be corrected, only approved or rejected")
        if action == "correct" and not (text and text.strip()):
            raise BadDecision("correct needs text")
        if action == "reject" and not (reason and reason.strip()):
            raise BadDecision("reject needs a reason")
        now = self.clock()
        before = t.state
        decision = Decision(action, approver, t.id, now, text if action == "correct" else None,
                            reason if action == "reject" else None)
        t.state = TicketState.DECIDED
        t.decision = decision
        ev = Event("decided", t.id, t.request_id, now, approver, {"action": action, "state_before": before.value})
        t.history.append(ev)
        try:
            self.store.update(t, t.version)
        except Conflict:
            raise AlreadyDecided(ticket_id) from None
        self._emit([ev])
        return decision

    def resume_snapshot(self, ticket_id: str) -> dict[str, Any]:
        t = self.store.get(ticket_id)
        if t is None:
            raise UnknownTicket(ticket_id)
        if t.state is not TicketState.DECIDED:
            raise QueueError("ticket is not decided yet")
        return t.snapshot

    def attach_result(self, ticket_id: str, result: dict[str, Any]) -> None:
        t = self.store.get(ticket_id)
        if t is None:
            raise UnknownTicket(ticket_id)
        if t.state is not TicketState.DECIDED:
            raise QueueError("ticket is not decided yet")
        json.dumps(result)
        t.result = result
        ev = Event("result_attached", t.id, t.request_id, self.clock(), "system", {"type": result.get("type")})
        t.history.append(ev)
        self.store.update(t, t.version)
        self._emit([ev])

    # -- sweep ----------------------------------------------------------------

    def sweep(self, now: float | None = None) -> list[Event]:
        """Move late tickets along. Never decides. Event times are the deadlines, not ``now``."""
        now = self.clock() if now is None else now
        emitted: list[Event] = []
        for t in self.store.list({TicketState.OPEN, TicketState.ESCALATED}):
            version, new_events = t.version, []
            while True:
                if t.state is TicketState.OPEN and now >= t.due_at:
                    if t.backups:
                        t.state = TicketState.ESCALATED
                        new_events.append(Event("escalated", t.id, t.request_id, t.due_at, "system", {"to": list(t.backups)}))
                    else:
                        t.state = TicketState.OVERDUE
                        new_events.append(Event("overdue", t.id, t.request_id, t.due_at, "system", {}))
                elif t.state is TicketState.ESCALATED and now >= t.backup_due_at:
                    t.state = TicketState.OVERDUE
                    new_events.append(Event("overdue", t.id, t.request_id, t.backup_due_at, "system", {}))
                else:
                    break
            if not new_events:
                continue
            t.history.extend(new_events)
            try:
                self.store.update(t, version)
            except Conflict:  # someone decided it meanwhile: leave it alone
                continue
            emitted += new_events
        self._emit(emitted)
        return emitted

    # -- reading --------------------------------------------------------------

    @staticmethod
    def public(t: Ticket) -> Ticket:
        """A copy without the private snapshot."""
        return dataclasses.replace(t, snapshot={}, history=list(t.history))

    def list_for(self, user: str) -> list[Ticket]:
        out = []
        for t in self.store.list(LATE_STATES):
            if user != t.requester and user in t.assigned():
                out.append(self.public(t))
        return out

    def get_status(self, request_id: str, user: str) -> dict[str, Any]:
        t = self.store.find_by_request(request_id)
        if t is None:
            raise UnknownTicket(request_id)
        if user != t.requester and user not in t.approvers and user not in t.backups:
            raise NotAllowed("not_a_party")
        d = t.decision
        return {
            "ticket_id": t.id,
            "state": t.state.value,
            "status": STATUS_NAMES[t.state],
            "due_at": t.backup_due_at if t.state is TicketState.ESCALATED else t.due_at,
            "assigned_to": list(t.assigned()) if t.state is not TicketState.DECIDED else [],
            "decision": {"action": d.action, "approver": d.approver, "at": d.at} if d else None,
            "result": t.result,
        }

    def stats(self) -> dict[str, Any]:
        counts: dict[str, int] = {s.value: 0 for s in TicketState}
        for t in self.store.list():
            counts[t.state.value] += 1
        return {"tickets": counts, "event_errors": self.event_errors}
