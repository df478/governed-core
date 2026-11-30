"""Governed(pack).handle(request): the one path every request takes.

request -> guardrails(in) -> budget.check -> workflow(prompts -> router -> provider)
        -> guardrails(out) -> audit.write -> result
"""
from __future__ import annotations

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
    Pending,
    Request,
    Result,
    Unavailable,
)
from core.workflow import RunAbort, State, StepContext, run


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

    # -- public ---------------------------------------------------------------

    def handle(self, request: Request) -> Result:
        rid = uuid.uuid4().hex
        rec: dict[str, Any] = {
            "request_id": rid,
            "timestamp": self.clock(),
            "user": request.user,
            "role": request.role,
            "input": request.text,
            "risk": request.risk,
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
        try:
            result = self._run(request, rid, rec)
        except Exception as e:  # a bug in a step must not skip the audit
            rec["steps"].append({"event": "error", "type": type(e).__name__, "message": str(e)})
            result = Blocked("internal_error")
        result = replace(result, request_id=rid)
        for k, v in rec.pop("extra").items():  # what services reported (documents consulted, ...)
            rec.setdefault(k, v)
        self.audit.write(rec)  # if this fails, the caller sees the error: no silent gaps
        return result

    # -- internals ------------------------------------------------------------

    def _run(self, request: Request, rid: str, rec: dict) -> Result:
        ctx = Ctx(request, rid, self.pack.name)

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

        models_used: list[str] = []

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
                risk=request.risk,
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
            models_used.append(res.model)
            return res.text

        sctx = StepContext(
            ctx, llm, self.pack.tools, rec["steps"], rec["tools"], self.pack.services, rec["extra"]
        )
        try:
            outcome = run(self.pack.steps, State(data={"input": text}), sctx, self.max_steps)
        except RunAbort as a:
            rec["decision"] = "unavailable" if isinstance(a.result, Unavailable) else "budget_exhausted"
            return a.result

        if outcome.status == "limit":
            rec["decision"] = "blocked"
            return Blocked(f"max_steps: {outcome.detail}")
        if outcome.status == "denied":
            rec["decision"] = "blocked"
            return Blocked(f"tool_not_allowed: {outcome.detail}")
        if outcome.status == "pending":
            rec["decision"] = "pending"
            return Pending(outcome.detail, state=dict(outcome.state.data))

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
        rec["decision"] = "answered"
        return Answer(
            text=out,
            model=rec["model"],
            tokens_in=rec["tokens_in"],
            tokens_out=rec["tokens_out"],
            cost=rec["cost"],
        )
