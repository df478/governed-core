"""Web API and page. Start it with:  python -m compliance_app   (or: uvicorn compliance_app.server:create_app --factory)"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from compliance_app.classify import classify
from compliance_app import llm_choice
from compliance_app.demo_users import APPROVER_ROLES, AUDIT_ROLES, OPS_ROLES, USERS
from compliance_app.ops import summarize
from core import Governed, load_pack
from core.guardrails import redact_pii
from core.trace import explain_chain, requester_view, with_model_names
from core.types import (
    Answer,
    Blocked,
    BudgetExhausted,
    Pending,
    Request,
    Unavailable,
    result_from_dict,
    result_to_dict,
)
from plugins.hitl import AlreadyDecided, BadDecision, NotAllowed, UnknownTicket, review

APP_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"

WAITING_TEXT = "Your question needs a review by a compliance officer before an answer is shown."
BLOCK_TEXT = {
    "prompt_injection": "This request was blocked by the safety rules. Ask a normal policy question instead.",
    "too_long": "This question is too long. Please shorten it.",
}


class AskBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    critical: bool = False  # only honoured in demo mode, to show the budget rule for critical requests


class DecisionBody(BaseModel):
    action: str
    text: str | None = None
    reason: str | None = None


class SpendBody(BaseModel):
    fraction: float = Field(ge=0, le=1.5)


class AdvanceBody(BaseModel):
    hours: float = Field(gt=0, le=240)


def create_app(
    pack_dir: str | Path | None = None,
    audit_path: str | Path | None = None,
    demo_mode: bool | None = None,
    clock: Callable[[], float] = time.time,
    providers: Any = None,
) -> FastAPI:
    demo = os.environ.get("DEMO_MODE") == "1" if demo_mode is None else demo_mode
    offset = {"seconds": 0.0}  # demo: move the clock forward to show the SLA rules
    now = lambda: clock() + offset["seconds"]

    pack = load_pack(pack_dir or APP_DIR / "pack")
    # Real model switch (COMPLIANCE_LLM=groq or hf). See compliance_app/llm_choice.py.
    model_label = llm_choice.apply(pack) if providers is None else llm_choice.DEMO_LABEL
    search_label = "meaning search (local MiniLM)" if llm_choice.apply_semantic(pack) else "word search"
    model_names = llm_choice.model_names(pack)

    gov = Governed(
        pack,
        audit_path=audit_path or Path(os.environ.get("AUDIT_PATH") or APP_DIR / "audit" / "compliance.jsonl"),
        providers=providers,
        clock=now,
    )
    queue = gov.pack.services["hitl"]
    requests: dict[str, dict[str, Any]] = {}  # request id -> {user, result}; in memory (demo)

    app = FastAPI(title="Compliance Assistant (demo)", version="0.1.0")
    app.state.gov = gov
    app.state.demo = demo

    # -- helpers --------------------------------------------------------------

    def current_user(x_demo_user: str | None = Header(default=None)) -> dict[str, str]:
        user = USERS.get(x_demo_user or "")
        if not user:
            raise HTTPException(401, "unknown demo user")
        return {"id": x_demo_user, **user}  # type: ignore[dict-item]

    def need(roles: set[str]) -> Callable[..., dict[str, str]]:
        def dep(user: dict[str, str] = Depends(current_user)) -> dict[str, str]:
            if user["role"] not in roles:
                raise HTTPException(403, "your role cannot do this")
            return user

        return dep

    def mode_name() -> str:
        return "saver" if gov.ledger.mode() in ("saver", "exhausted") else "normal"

    def present(result: Any) -> dict[str, Any]:
        """What the requester may see. Never the draft, the snapshot or the ticket contents."""
        base = {"request_id": result.request_id, "mode": mode_name(), "data": {}, "ticket_id": None}
        if isinstance(result, Answer):
            return {**base, "status": result.data.get("status", "answered"), "text": result.text,
                    "data": result.data, "model": result.model, "cost": result.cost}
        if isinstance(result, Pending):
            return {**base, "status": "waiting_review", "text": WAITING_TEXT, "reason": result.reason,
                    "ticket_id": result.ticket_id}
        if isinstance(result, Unavailable):
            return {**base, "status": "unavailable", "text": "The service is not available right now. Try again later."}
        if isinstance(result, BudgetExhausted):
            return {**base, "status": "budget_limited", "reason": result.reason,
                    "text": "The usage limit was reached. Only critical requests can run now."}
        assert isinstance(result, Blocked)
        if result.reason.startswith("rejected:"):
            return {**base, "status": "rejected", "text": f"A reviewer rejected this request. {result.reason[9:].strip()}"}
        key = result.reason.split(":", 1)[0]
        return {**base, "status": "blocked", "reason": result.reason,
                "text": BLOCK_TEXT.get(key, "This request could not be completed.")}

    def review_info(st: dict[str, Any]) -> dict[str, Any]:
        return {"status": st["status"], "due_at": st["due_at"], "now": now(), "with_backup": st["state"] in ("escalated", "overdue")}

    def ticket_row(t: Any) -> dict[str, Any]:
        return {
            "ticket_id": t.id, "request_id": t.request_id, "requester": t.requester, "requester_role": t.requester_role,
            "kind": t.kind, "reason": t.reason, "state": t.state.value, "created_at": t.created_at,
            "due_at": t.backup_due_at if t.state.value in ("escalated", "overdue") else t.due_at,
            "overdue": t.state.value == "overdue", "assigned_to": list(t.assigned()), "view": t.view, "now": now(),
        }

    # -- routes ---------------------------------------------------------------

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "demo": demo, "model_mode": model_label, "search_mode": search_label, "pack": gov.pack.name,
                "cache": gov.pack.services["cache"].stats.as_dict() if "cache" in gov.pack.services else None}

    @app.get("/api/users")
    def users() -> list[dict[str, str]]:
        return [{"id": k, **v} for k, v in USERS.items()]

    @app.get("/api/me")
    def me(user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        r = user["role"]
        return {**user, "can": {"approve": r in APPROVER_ROLES, "audit": r in AUDIT_ROLES, "ops": r in OPS_ROLES},
                "demo": demo, "mode": mode_name(), "now": now(), "model_mode": model_label, "search_mode": search_label,
                "model_names": model_names}

    @app.post("/api/ask")
    def ask(body: AskBody, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        queue.sweep()
        req = Request(user["id"], user["role"], body.text, critical=bool(body.critical and demo))
        result = gov.handle(req)
        if isinstance(result, BudgetExhausted) and result.reason == "monthly_cap":
            if classify(body.text).risk in ("medium", "high"):  # R7.3: a person answers it by hand
                tid = gov.queue_manual(req, result.request_id, "budget:manual", {"question": redact_pii(body.text)})
                if tid:
                    result = Pending("budget:manual", result.request_id, ticket_id=tid)
        requests[result.request_id] = {"user": user["id"], "result": result_to_dict(result),
                                       "question": redact_pii(body.text), "at": now()}
        return present(result)

    @app.get("/api/my-requests")
    def my_requests(user: dict[str, str] = Depends(current_user)) -> list[dict[str, Any]]:
        """The signed-in user's own requests, newest first, with their current status."""
        queue.sweep()
        mine = [(rid, e) for rid, e in requests.items() if e["user"] == user["id"]]
        mine.sort(key=lambda x: x[1].get("at", 0), reverse=True)
        return [{**current_status(rid, e, user), "request_id": rid, "question": e.get("question", ""),
                 "at": e.get("at")} for rid, e in mine[:20]]

    @app.get("/api/requests/{request_id}")
    def request_status(request_id: str, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        entry = requests.get(request_id)
        if not entry or entry["user"] != user["id"]:
            raise HTTPException(404, "unknown request")  # same answer for "not yours" and "not there"
        queue.sweep()
        return current_status(request_id, entry, user)

    def current_status(request_id: str, entry: dict[str, Any], user: dict[str, str]) -> dict[str, Any]:
        result = result_from_dict(entry["result"])
        review_state = None
        for _ in range(5):  # follow a chain of holds
            if not isinstance(result, Pending) or not result.request_id:
                break
            try:
                st = queue.get_status(result.request_id, user["id"])
            except (UnknownTicket, NotAllowed):
                break
            review_state = review_info(st)
            if st["state"] == "decided" and st["result"]:
                result = result_from_dict(st["result"])
                continue
            break
        out = present(result)
        if review_state and out["status"] == "waiting_review":
            out["review"] = review_state
            out["status"] = {"escalated_to_backup": "escalated_to_backup", "overdue": "overdue"}.get(
                review_state["status"], "waiting_review")
        return out

    @app.get("/api/requests/{request_id}/trace")
    def request_trace(request_id: str, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        """The path a request took through the controls, read from the audit log."""
        entry = requests.get(request_id)
        auditor = user["role"] in AUDIT_ROLES
        if not auditor and (not entry or entry["user"] != user["id"]):
            raise HTTPException(404, "unknown request")
        chain = with_model_names(explain_chain(gov.audit.read(), request_id), model_names)
        if not chain:
            raise HTTPException(404, "unknown request")
        return {"request_id": request_id, "chain": chain if auditor else requester_view(chain)}

    @app.get("/api/approvals")
    def approvals(user: dict[str, str] = Depends(need(APPROVER_ROLES))) -> list[dict[str, Any]]:
        queue.sweep()
        return [ticket_row(t) for t in queue.list_for(user["id"])]

    @app.post("/api/approvals/{ticket_id}/decision")
    def decide(ticket_id: str, body: DecisionBody, user: dict[str, str] = Depends(need(APPROVER_ROLES))) -> dict[str, Any]:
        t = queue.store.get(ticket_id)
        if t is not None and t.reason.startswith("budget:") and body.action == "approve":
            raise HTTPException(422, "a request held for budget reasons can only be answered by hand (correct) or rejected")
        try:
            result = review(gov, ticket_id, user["id"], body.action, body.text, body.reason)
        except UnknownTicket:
            raise HTTPException(404, "unknown ticket") from None
        except NotAllowed as e:
            raise HTTPException(403, f"not allowed: {e.args[0]}") from None
        except AlreadyDecided:
            raise HTTPException(409, "this ticket was already decided") from None
        except BadDecision as e:
            raise HTTPException(422, str(e)) from None
        return present(result)

    @app.get("/api/audit")
    def audit(limit: int = Query(50, ge=1, le=200), user: dict[str, str] = Depends(need(AUDIT_ROLES))) -> list[dict[str, Any]]:
        return list(reversed(gov.audit.read()[-limit:]))

    @app.get("/api/audit/verify")
    def audit_verify(user: dict[str, str] = Depends(need(AUDIT_ROLES))) -> dict[str, Any]:
        v = gov.audit.verify()
        return {"ok": v.ok, "records": v.records, "broken_at": v.broken_at, "reason": v.reason}

    @app.get("/api/ops/summary")
    def ops_summary(user: dict[str, str] = Depends(need(OPS_ROLES))) -> dict[str, Any]:
        queue.sweep()
        out = summarize(gov.audit.read(), gov.ledger.monthly_usd, queue.stats()["tickets"])
        cache = gov.pack.services.get("cache")
        out["cache"] = {**cache.stats.as_dict(), "entries": cache.size()} if cache else None
        out["search_mode"] = search_label
        return out

    # -- demo controls (only with DEMO_MODE=1) ---------------------------------

    def need_demo(user: dict[str, str] = Depends(current_user)) -> dict[str, str]:
        if not demo:
            raise HTTPException(404, "not found")
        return user

    @app.post("/api/admin/sweep")
    def admin_sweep(user: dict[str, str] = Depends(need_demo)) -> dict[str, Any]:
        events = queue.sweep()
        return {"moved": [{"event": e.event, "ticket_id": e.ticket_id} for e in events]}

    @app.post("/api/admin/demo/spend")
    def demo_spend(body: SpendBody, user: dict[str, str] = Depends(need_demo)) -> dict[str, Any]:
        gov.ledger.total = gov.ledger.monthly_usd * body.fraction
        return {"spend_usd": gov.ledger.total, "mode": mode_name()}

    @app.post("/api/admin/demo/advance")
    def demo_advance(body: AdvanceBody, user: dict[str, str] = Depends(need_demo)) -> dict[str, Any]:
        offset["seconds"] += body.hours * 3600
        return {"moved": [{"event": e.event, "ticket_id": e.ticket_id} for e in queue.sweep()], "offset_hours": offset["seconds"] / 3600}

    # -- page -----------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
