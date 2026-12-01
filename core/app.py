"""Governed(pack).handle(request): the one path every request takes.

request -> guardrails(in) -> budget.check -> workflow(prompts -> router -> provider)
        -> guardrails(out) -> audit.write -> result

A run may pause for a human (``Pending``). ``resume`` continues it after a decision.
"""
from __future__ import annotations

import copy
import json
import time
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Mapping

from core.audit import AuditLog
from core.budget import Ledger
from core.guardrails import redact_obj, run_checks
from core.pack import Pack, PackError, resolve
from core.providers import BedrockProvider, FakeProvider, Provider
from core.router import Router
from core.types import (
    Answer,
    Blocked,
    BudgetExhausted,
    Ctx,
    Decision,
    Pending,
    Request,
    Result,
    Unavailable,
    meta_problem,
)
from core.workflow import Grant, RunAbort, State, StepContext, args_hash, run

SNAPSHOT_VERSION = 1
DEFAULT_MAX_HOLDS = 3


def build_providers(pack: Pack) -> dict[str, Provider]:
    out: dict[str, Provider] = {}
    for model in pack.approved_models:
        spec = dict(pack.providers.get(model, {"type": "fake"}))
        kind = spec.pop("type", "fake")
        if kind == "fake":
            out[model] = FakeProvider(name=model, **spec)
        elif kind == "bedrock":
            out[model] = BedrockProvider(name=model, **spec)
        else:
            out[model] = resolve(pack.root, kind)(name=model, **spec)
    return out


class Governed:
    def __init__(
        self,
        pack: Pack,
        audit_path: str | Path | None = None,
        providers: Mapping[str, Provider] | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.pack = pack
        self.clock = clock
        b = pack.get("budget", default={})
        self.ledger = Ledger(
            prices=pack.prices,
            monthly_usd=b["monthly_usd"],
            per_user_usd=b["per_user_usd"],
            rate_per_min=b["rate_per_min"],
            saver_threshold=b.get("saver_threshold", 0.8),
            clock=clock,
        )
        self.router = Router(
            providers=providers if providers is not None else build_providers(pack),
            approved=pack.approved_models,
            routing=pack.routing,
            fallback=pack.fallback,
            retries=pack.get("retries", default=2),
            timeout_s=pack.get("timeout_s", default=10),
            backoff_s=pack.get("backoff_s", default=0.2),
            sleep=sleep,
        )
        self.audit = AuditLog(audit_path or Path("audit") / f"{pack.name}.jsonl", redact=redact_obj)
        self.max_tokens = int(pack.get("max_tokens", default=1024))
        self.saver_max_tokens = int(pack.get("saver_max_tokens", default=256))
        self.max_steps = int(pack.get("workflow", "max_steps", default=8))
        self.max_holds = int(pack.get("hitl", "max_holds", default=DEFAULT_MAX_HOLDS))
        queue = pack.services.get("hitl")
        if queue is not None:  # the queue shares our clock and writes its events to our audit log
            queue.clock = clock
            queue.set_event_sink(self._write_event)
        cache = pack.services.get("cache")
        if cache is not None:  # time-to-live follows the same clock
            cache.clock = clock

    # -- public ---------------------------------------------------------------

    def handle(self, request: Request) -> Result:
        t0 = time.perf_counter()
        rid = uuid.uuid4().hex
        rec = self._new_record(request, rid, request.text)
        try:
            result = self._run(request, rid, rec)
        except Exception as e:  # a bug in a step must not skip the audit
            rec["steps"].append({"event": "error", "type": type(e).__name__, "message": str(e)})
            result = Blocked("internal_error")
        return self._finish(rec, rid, result, t0)

    def queue_manual(self, request: Request, request_id: str, reason: str, view: dict) -> str | None:
        """Open a review ticket that a person answers by hand ("correct"). For a request the
        system cannot run (for example the budget is spent). Returns the ticket id, or None
        if there is no queue or it failed. The question text is redacted first."""
        queue = self.pack.services.get("hitl")
        if queue is None:
            return None
        text, _, _ = run_checks([c for c in self.pack.checks_in if getattr(c, "name", "") == "pii"], request.text,
                                Ctx(request, request_id, self.pack.name), "input")
        snapshot = {
            "v": SNAPSHOT_VERSION,
            "pack": self.pack.name,
            "request": {"user": request.user, "role": request.role, "text": text, "risk": request.risk,
                        "critical": request.critical, "meta": dict(request.meta)},
            "request_id": request_id,
            "holds": 1,
            "state": {"data": {"input": text}, "output": None},
            "pause": {"kind": "step", "step": self.pack.steps[-1].name, "next_index": len(self.pack.steps),
                      "tool": None, "args": None},
        }
        try:
            return queue.open(request_id=request_id, requester=request.user, requester_role=request.role,
                              kind="step", reason=reason, view=view, snapshot=snapshot)
        except Exception:
            return None

    def resume(self, snapshot: dict, decision: Decision) -> Result:
        """Continue a held run after a human decision. Writes its own audit record."""
        t0 = time.perf_counter()
        rid = uuid.uuid4().hex
        req_d = snapshot.get("request") or {}
        try:
            first = Request(**req_d)
        except TypeError:  # damaged snapshot: still audited, then refused as stale
            first = Request("?", "?", "")
        rec = self._new_record(first, rid, first.text)
        rec["resumes"] = snapshot.get("request_id")
        rec["human"] = {
            "approver": decision.approver,
            "action": decision.action,
            "ticket": decision.ticket_id,
            "at": decision.at,
        }
        try:
            result = self._resume(snapshot, decision, rid, rec)
        except Exception as e:
            rec["steps"].append({"event": "error", "type": type(e).__name__, "message": str(e)})
            result = Blocked("internal_error")
        return self._finish(rec, rid, result, t0)

    # -- internals ------------------------------------------------------------

    def _new_record(self, request: Request, rid: str, text: str) -> dict[str, Any]:
        return {
            "request_id": rid,
            "timestamp": self.clock(),
            "user": request.user,
            "role": request.role,
            "input": text,
            "meta": dict(request.meta) if meta_problem(request.meta) is None else {"invalid": True},
            "risk": request.risk,
            "risk_initial": request.risk,
            "steps": [],
            "tools": [],
            "prompts": [],
            "model": None,
            "tokens_in": 0,
            "tokens_out": 0,
            "cost": 0.0,
            "output": None,
            "decision": "error",
            "extra": {},
        }

    def _finish(self, rec: dict, rid: str, result: Result, t0: float) -> Result:
        result = replace(result, request_id=rid)
        rec["duration_ms"] = int((time.perf_counter() - t0) * 1000)
        for k, v in rec.pop("extra").items():  # what services reported (documents consulted, ...)
            rec.setdefault(k, v)
        self.audit.write(rec)  # if this fails, the caller sees the error: no silent gaps
        return result

    def _write_event(self, event: Any) -> None:
        self.audit.write(
            {
                "event": event.event,
                "ticket_id": event.ticket_id,
                "request_id": event.request_id,
                "at": event.at,
                "actor": event.actor,
                "details": event.details,
                "timestamp": self.clock(),
            }
        )

    def _run(self, request: Request, rid: str, rec: dict) -> Result:
        ctx = Ctx(request, rid, self.pack.name)

        problem = meta_problem(request.meta)
        if problem:  # before guardrails: a label that could carry text is refused, not filtered
            rec["steps"].append({"event": "bad_meta", "detail": problem})
            rec["decision"] = "blocked"
            return Blocked("bad_meta")

        text, reason, ev = run_checks(self.pack.checks_in, request.text, ctx, "input")
        rec["steps"] += ev
        if reason:
            rec["decision"] = "blocked"
            return Blocked(reason)

        verdict = self.ledger.check(request.user, request.critical)
        if not verdict.allowed:
            rec["steps"].append({"event": "budget_refused", "reason": verdict.reason})
            rec["decision"] = "budget_exhausted"
            return BudgetExhausted(verdict.reason)

        return self._continue(request, rid, rec, ctx, State(data={"input": text}), 0, [], 0, text)

    def _resume(self, snap: dict, decision: Decision, rid: str, rec: dict) -> Result:
        names = [s.name for s in self.pack.steps]
        pause = snap.get("pause") or {}
        if (
            snap.get("v") != SNAPSHOT_VERSION
            or snap.get("pack") != self.pack.name
            or pause.get("step") not in names
            or not isinstance(pause.get("next_index"), int)
            or not 0 <= pause["next_index"] <= len(names)
        ):
            rec["steps"].append({"event": "stale_snapshot"})
            rec["decision"] = "blocked"
            return Blocked("stale_snapshot")
        if decision.action not in ("approve", "correct", "reject"):
            rec["decision"] = "blocked"
            return Blocked("bad_decision")
        if decision.action == "reject":
            rec["decision"] = "rejected"
            return Blocked(f"rejected: {decision.reason or 'no reason given'}")
        if pause["kind"] == "tool" and decision.action != "approve":
            rec["decision"] = "blocked"
            return Blocked("bad_decision")

        try:
            request = Request(**snap["request"])
        except TypeError:
            request = None
        if request is None or meta_problem(request.meta):
            rec["steps"].append({"event": "stale_snapshot"})
            rec["decision"] = "blocked"
            return Blocked("stale_snapshot")
        if decision.action == "approve":  # a person's own text costs nothing, so only approve is checked
            verdict = self.ledger.check(request.user, request.critical, record=False)  # no rate-limit count
            if not verdict.allowed:
                rec["steps"].append({"event": "budget_refused", "reason": verdict.reason})
                rec["decision"] = "budget_exhausted"
                return BudgetExhausted(verdict.reason)

        state = State(data=copy.deepcopy(snap["state"]["data"]), output=snap["state"]["output"])
        state.data["human"] = {"approver": decision.approver, "action": decision.action}  # steps may read it
        text = request.text
        grants: list[Grant] = []
        if pause["kind"] == "tool":
            grants.append(Grant(pause["tool"], args_hash(pause["tool"], pause["args"]), decision.approver))
        else:
            draft = state.data.get("draft")
            if decision.action == "correct":
                state.output = decision.text
                state.data["human"]["corrected"] = True
                rec["human"]["corrected"] = True
            elif state.output is None and isinstance(draft, str) and draft:
                state.output = draft
        ctx = Ctx(request, rid, self.pack.name)
        return self._continue(
            request, rid, rec, ctx, state, pause["next_index"], grants, int(snap.get("holds", 1)), text
        )

    def _continue(
        self,
        request: Request,
        rid: str,
        rec: dict,
        ctx: Ctx,
        state: State,
        start: int,
        grants: list[Grant],
        holds: int,
        text: str,
    ) -> Result:
        def llm(prompt_id: str, variables: dict) -> str:
            v = self.ledger.check(request.user, request.critical, record=False)
            if not v.allowed:
                raise RunAbort(BudgetExhausted(v.reason))
            prompt, meta = self.pack.prompts.render(prompt_id, variables)
            rec["prompts"].append({"name": meta.id, "version": meta.version})
            saver = v.mode == "saver"
            trace: list[dict] = []
            res = self.router.complete(
                prompt,
                risk=sctx.risk,  # may have been raised by a step
                max_tokens=self.saver_max_tokens if saver else self.max_tokens,
                saver_model=self.ledger.cheapest(self.pack.approved_models) if saver else None,
                trace=trace,
            )
            rec["steps"] += trace
            if isinstance(res, Unavailable):
                raise RunAbort(res)
            cost = self.ledger.add(request.user, res.model, res.tokens_in, res.tokens_out)
            rec["tokens_in"] += res.tokens_in
            rec["tokens_out"] += res.tokens_out
            rec["cost"] += cost
            rec["model"] = res.model
            return res.text

        def render(prompt_id: str, variables: dict) -> str:
            prompt, meta = self.pack.prompts.render(prompt_id, variables)
            rec["prompts"].append({"name": meta.id, "version": meta.version})
            return prompt

        sctx = StepContext(
            ctx, llm, self.pack.tools, rec["steps"], rec["tools"], self.pack.services, rec["extra"], grants, render
        )
        try:
            outcome = run(self.pack.steps, state, sctx, self.max_steps, start)
        except RunAbort as a:
            rec["risk"] = sctx.risk
            rec["decision"] = "unavailable" if isinstance(a.result, Unavailable) else "budget_exhausted"
            return a.result
        rec["risk"] = sctx.risk

        if outcome.status == "limit":
            rec["decision"] = "blocked"
            return Blocked(f"max_steps: {outcome.detail}")
        if outcome.status == "denied":
            rec["decision"] = "blocked"
            return Blocked(f"tool_not_allowed: {outcome.detail}")
        if outcome.status == "pending":
            return self._hold(request, rid, rec, outcome, holds, text)

        out = outcome.state.output
        if out is None:
            rec["decision"] = "blocked"
            return Blocked("no_output")
        out, reason, ev = run_checks(self.pack.checks_out, out, ctx, "output")
        rec["steps"] += ev
        if reason:
            rec["decision"] = "blocked"
            return Blocked(reason)
        rec["output"] = out
        named = outcome.state.data.get("audit_decision")  # a step may name the audit decision (e.g. "abstained")
        rec["decision"] = named if isinstance(named, str) else "answered"
        shown = outcome.state.data.get("result")
        data = dict(shown) if isinstance(shown, dict) else {}
        data.setdefault("risk", sctx.risk)
        if "human" in outcome.state.data:
            data["human"] = outcome.state.data["human"]
        return Answer(
            text=out,
            model=rec["model"],
            tokens_in=rec["tokens_in"],
            tokens_out=rec["tokens_out"],
            cost=rec["cost"],
            data=data,
        )

    def _hold(self, request: Request, rid: str, rec: dict, outcome: Any, holds: int, text: str) -> Result:
        """Turn a paused run into a Pending. With a review queue, fail closed if it cannot be held."""
        queue = self.pack.services.get("hitl")
        snapshot = {
            "v": SNAPSHOT_VERSION,
            "pack": self.pack.name,
            "request": {
                "user": request.user,
                "role": request.role,
                "text": text,  # after input redaction
                "risk": rec["risk"],  # the level reached so far, so a resume keeps it
                "critical": request.critical,
                "meta": dict(request.meta),  # labels only (checked), so safe to keep
            },
            "request_id": rid,
            "holds": holds + 1,
            "state": {"data": outcome.state.data, "output": outcome.state.output},
            "pause": outcome.pause,
        }
        ticket_id = None
        if queue is not None:
            if holds + 1 > self.max_holds:
                rec["steps"].append({"event": "too_many_holds", "max": self.max_holds})
                rec["decision"] = "blocked"
                return Blocked("too_many_holds")
            try:
                json.dumps(snapshot)  # must be JSON-safe, or we cannot resume it
                ticket_id = queue.open(
                    request_id=rid,
                    requester=request.user,
                    requester_role=request.role,
                    kind=outcome.pause["kind"],
                    reason=outcome.detail,
                    view={
                        **outcome.state.data.get("review_view", {}),
                        # a person approving a tool call must see exactly which call
                        **({"tool": outcome.pause["tool"], "args": outcome.pause["args"]} if outcome.pause["kind"] == "tool" else {}),
                    },
                    snapshot=snapshot,
                )
            except Exception as e:
                rec["steps"].append({"event": "hold_failed", "type": type(e).__name__, "message": str(e)})
                rec["decision"] = "blocked"
                return Blocked("hold_failed")
            rec["ticket_id"] = ticket_id
        rec["decision"] = "pending"
        public = outcome.state.data.get("public")
        return Pending(
            outcome.detail,
            state=public if isinstance(public, dict) else {},  # only what a step marked as public
            ticket_id=ticket_id,
            snapshot=snapshot,
        )
