"""Web API of the support copilot (R8). Every chat message is one governed request."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from core import Governed, load_pack
from core.trace import explain_chain, requester_view, with_model_names
from core.types import Answer, Blocked, BudgetExhausted, Pending, Request, Unavailable, result_from_dict, result_to_dict
from plugins.hitl import AlreadyDecided, BadDecision, NotAllowed, UnknownTicket, review
from support_app import llm_choice
from support_app.demo_users import APPROVER_ROLES, AUDIT_ROLES, OPS_ROLES, QUEUE_ROLES, USERS
from support_app.ops import summarize
from support_app.threads import NotFound, ThreadStore
from support_app.tickets import TicketDraft, TicketStore

APP_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
P1_RED_AFTER_S = 3600

WAITING_TEXT = "This needs a support lead's approval. Nothing happens until they decide. This page updates by itself."
BLOCK_TEXT = {
    "prompt_injection": "This message was blocked by the safety rules. Describe your IT problem in normal words.",
    "too_long": "This message is too long. Please shorten it.",
}


class ChatBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, max_length=64)


class ConfirmBody(BaseModel):
    thread_id: str = Field(max_length=64)
    draft_id: str = Field(max_length=64)
    title: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, max_length=2000)


class DecisionBody(BaseModel):
    action: str
    text: str | None = None
    reason: str | None = None


class AdvanceBody(BaseModel):
    hours: float = Field(gt=0, le=240)


def _assistant_summary(res: dict[str, Any]) -> tuple[str, str, dict]:
    """What the thread keeps of an assistant turn: short text (the model sees it as history)."""
    d = res.get("data") or {}
    kind = d.get("kind", "status")
    if kind == "steps":
        titles = ", ".join(dict.fromkeys(s["title"] for s in d.get("sources", []))) or "the procedures"
        return f"Gave {len(d.get('steps', []))} steps from {titles}.", "steps", {"steps": d.get("steps", [])}
    if kind == "ticket_draft":
        t = d.get("ticket_draft") or {}
        return f"Prepared a {t.get('priority', '')} ticket draft: {t.get('title', '')}.", "ticket_draft", {"draft_id": d.get("draft_id")}
    if kind == "ticket_opened":
        return f"Opened ticket {d.get('ticket_id')}.", "ticket_opened", {"ticket_id": d.get("ticket_id")}
    if kind == "action_done":
        return f"Done after approval: {d.get('summary', '')}.", "action_done", {}
    return f"Status: {res.get('status')}.", "status", {}


def create_app(
    pack_dir: str | Path | None = None,
    audit_path: str | Path | None = None,
    demo_mode: bool | None = None,
    clock: Callable[[], float] = time.time,
    providers: Any = None,
) -> FastAPI:
    demo = os.environ.get("DEMO_MODE") == "1" if demo_mode is None else demo_mode
    offset = {"seconds": 0.0}
    now = lambda: clock() + offset["seconds"]

    pack = load_pack(pack_dir or APP_DIR / "pack")
    model_label = llm_choice.apply(pack) if providers is None else llm_choice.DEMO_LABEL
    search_label = "meaning search (local MiniLM)" if llm_choice.apply_semantic(pack) else "word search"
    model_names = llm_choice.model_names(pack)
    threads = ThreadStore(now)
    pack.services["threads"] = threads
    TicketStore.clock = staticmethod(now)  # ticket ages follow the same clock as the review deadlines
    gov = Governed(pack, audit_path=audit_path or Path(os.environ.get("AUDIT_PATH") or APP_DIR / "audit" / "support.jsonl"),
                   providers=providers, clock=now)
    queue = gov.pack.services["hitl"]
    requests: dict[str, dict[str, Any]] = {}  # request id -> {user, result, thread_id}; in memory (demo)

    app = FastAPI(title="Internal Support Copilot (demo)", version="0.1.0")
    app.state.gov = gov
    app.state.threads = threads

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
        """What the requester may see. Never a held draft or the ticket contents."""
        base = {"request_id": result.request_id, "mode": mode_name(), "data": {}}
        if isinstance(result, Answer):
            return {**base, "status": result.data.get("status", "answered"), "text": result.text, "data": result.data,
                    "model": result.model, "cost": result.cost}
        if isinstance(result, Pending):
            return {**base, "status": "waiting_review", "text": WAITING_TEXT, "reason": result.reason}
        if isinstance(result, Unavailable):
            return {**base, "status": "unavailable", "text": "The service is not available right now. Try again later."}
        if isinstance(result, BudgetExhausted):
            return {**base, "status": "budget_limited", "text": "The usage limit was reached. Try again later."}
        assert isinstance(result, Blocked)
        if result.reason.startswith("rejected:"):
            return {**base, "status": "rejected", "text": f"A support lead rejected this request. {result.reason[9:].strip()}"}
        return {**base, "status": "blocked", "reason": result.reason.split(":", 1)[0],
                "text": BLOCK_TEXT.get(result.reason.split(":", 1)[0], "This request could not be completed.")}

    def current_status(entry: dict[str, Any], user: dict[str, str]) -> dict[str, Any]:
        result = result_from_dict(entry["result"])
        review_state = None
        for _ in range(5):  # follow a chain of holds
            if not isinstance(result, Pending) or not result.request_id:
                break
            try:
                st = queue.get_status(result.request_id, user["id"])
            except (UnknownTicket, NotAllowed):
                break
            review_state = {"status": st["status"], "due_at": st["due_at"], "now": now(),
                            "with_backup": st["state"] in ("escalated", "overdue")}
            if st["state"] == "decided" and st["result"]:
                result = result_from_dict(st["result"])
                continue
            break
        out = present(result)
        if review_state and out["status"] == "waiting_review":
            out["review"] = review_state
            out["status"] = {"escalated_to_backup": "escalated_to_backup", "overdue": "overdue"}.get(review_state["status"], "waiting_review")
        return out

    def remember(result: Any, user: dict[str, str], thread_id: str) -> dict[str, Any]:
        requests[result.request_id] = {"user": user["id"], "result": result_to_dict(result), "thread_id": thread_id, "at": now()}
        out = {**present(result), "thread_id": thread_id}
        text, kind, data = _assistant_summary(out)
        threads.add(thread_id, user["id"], "assistant", text, kind=kind, data=data)
        return out

    # -- routes ---------------------------------------------------------------------------------

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "demo": demo, "model_mode": model_label, "search_mode": search_label, "pack": gov.pack.name}

    @app.get("/api/users")
    def users() -> list[dict[str, str]]:
        return [{"id": k, **v} for k, v in USERS.items()]

    @app.get("/api/me")
    def me(user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        r = user["role"]
        return {**user, "can": {"queue": r in QUEUE_ROLES, "approve": r in APPROVER_ROLES, "audit": r in AUDIT_ROLES,
                                "ops": r in OPS_ROLES}, "demo": demo, "mode": mode_name(), "model_mode": model_label,
                "search_mode": search_label, "model_names": model_names}

    @app.post("/api/chat")
    def chat(body: ChatBody, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        queue.sweep()
        try:
            thread = threads.get_or_create(body.thread_id, user["id"])
        except NotFound:
            raise HTTPException(404, "unknown conversation") from None  # same for "not yours"
        result = gov.handle(Request(user["id"], user["role"], body.text, meta={"thread_id": thread.id}))
        threads.add(thread.id, user["id"], "user", body.text)  # stored redacted
        return remember(result, user, thread.id)

    @app.get("/api/threads/{thread_id}")
    def thread_view(thread_id: str, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        try:
            return threads.view(thread_id, user["id"])
        except NotFound:
            raise HTTPException(404, "unknown conversation") from None

    @app.get("/api/requests/{request_id}")
    def request_status(request_id: str, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        entry = requests.get(request_id)
        if not entry or entry["user"] != user["id"]:
            raise HTTPException(404, "unknown request")
        queue.sweep()
        return {**current_status(entry, user), "request_id": request_id, "thread_id": entry["thread_id"]}

    @app.get("/api/requests/{request_id}/trace")
    def request_trace(request_id: str, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        """The path a message took through the controls, read from the audit log."""
        entry = requests.get(request_id)
        auditor = user["role"] in AUDIT_ROLES
        if not auditor and (not entry or entry["user"] != user["id"]):
            raise HTTPException(404, "unknown request")
        chain = with_model_names(explain_chain(gov.audit.read(), request_id), model_names)
        if not chain:
            raise HTTPException(404, "unknown request")
        return {"request_id": request_id, "chain": chain if auditor else requester_view(chain)}

    @app.post("/api/tickets/confirm")
    def confirm(body: ConfirmBody, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        try:
            draft = threads.peek_draft(body.thread_id, user["id"], body.draft_id)
        except NotFound:
            raise HTTPException(404, "unknown ticket draft") from None
        changes = {k: v for k, v in (("title", body.title), ("summary", body.summary)) if v is not None}
        try:
            TicketDraft.model_validate({**draft, **changes})  # the person's edits must still be a valid ticket
        except ValidationError as e:
            raise HTTPException(422, f"the ticket is not valid: {e.error_count()} problem(s)") from None
        if changes:
            threads.update_draft(body.thread_id, user["id"], body.draft_id, changes)
        result = gov.handle(Request(user["id"], user["role"], "Open the ticket draft",
                                    meta={"thread_id": body.thread_id, "intent": "open_ticket", "draft_id": body.draft_id}))
        return remember(result, user, body.thread_id)

    def ticket_row(t: dict) -> dict[str, Any]:
        age = now() - t["created_at"]
        return {**t, "age_s": int(age), "late": t["priority"] == "P1" and t["status"] == "open" and age > P1_RED_AFTER_S}

    @app.get("/api/my-tickets")
    def my_tickets(user: dict[str, str] = Depends(current_user)) -> list[dict[str, Any]]:
        return [ticket_row(t) for t in TicketStore.mine(user["id"])]

    @app.get("/api/queue")
    def ticket_queue(user: dict[str, str] = Depends(need(QUEUE_ROLES))) -> list[dict[str, Any]]:
        return [ticket_row(t) for t in TicketStore.queue()]

    @app.get("/api/approvals")
    def approvals(user: dict[str, str] = Depends(need(APPROVER_ROLES))) -> list[dict[str, Any]]:
        queue.sweep()
        out = []
        for t in queue.list_for(user["id"]):
            out.append({"ticket_id": t.id, "request_id": t.request_id, "requester": t.requester,
                        "requester_role": t.requester_role, "kind": t.kind, "reason": t.reason, "state": t.state.value,
                        "due_at": t.backup_due_at if t.state.value in ("escalated", "overdue") else t.due_at,
                        "view": t.view, "now": now(), "own": t.requester == user["id"]})
        return out

    @app.post("/api/approvals/{ticket_id}/decision")
    def decide(ticket_id: str, body: DecisionBody, user: dict[str, str] = Depends(need(APPROVER_ROLES))) -> dict[str, Any]:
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
        out = summarize(gov.audit.read(), gov.ledger.monthly_usd, queue.stats()["tickets"], TicketStore.all())
        cache = gov.pack.services.get("cache")
        out["cache"] = {**cache.stats.as_dict(), "entries": cache.size()} if cache else None
        out["search_mode"] = search_label
        return out

    # -- demo controls (only with DEMO_MODE=1) ---------------------------------------------------

    def need_demo(user: dict[str, str] = Depends(current_user)) -> dict[str, str]:
        if not demo:
            raise HTTPException(404, "not found")
        return user

    @app.post("/api/admin/demo/advance")
    def demo_advance(body: AdvanceBody, user: dict[str, str] = Depends(need_demo)) -> dict[str, Any]:
        offset["seconds"] += body.hours * 3600
        return {"moved": [{"event": e.event, "ticket_id": e.ticket_id} for e in queue.sweep()],
                "offset_hours": offset["seconds"] / 3600}

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
