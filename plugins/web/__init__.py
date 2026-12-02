"""Optional web plugin: a ready API and page for any pack (ask, status, path, approvals, audit).

    from plugins.web import create_app
    app = create_app(PACK_DIR, users={...}, approver_roles={...}, audit_roles={...}, title="My app")

The two shipped apps have their own servers; new apps made with `python -m scaffold` use this one,
so a new app is a pack plus about ten lines. No domain words here.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Callable, Mapping

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core import Governed, load_pack
from core.trace import explain_chain, requester_view
from core.types import Answer, Blocked, BudgetExhausted, Pending, Request, Unavailable, result_from_dict, result_to_dict
from plugins.hitl import AlreadyDecided, BadDecision, NotAllowed, UnknownTicket, review

STATIC_DIR = Path(__file__).resolve().parent / "static"
WAITING = ("waiting_review", "escalated_to_backup", "overdue")


class AskBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class DecisionBody(BaseModel):
    action: str
    text: str | None = None
    reason: str | None = None


def present(result: Any, mode: str = "normal") -> dict[str, Any]:
    """What the requester may see. Never a held draft, a snapshot or ticket contents."""
    base = {"request_id": result.request_id, "mode": mode, "data": {}}
    if isinstance(result, Answer):
        return {**base, "status": result.data.get("status", "answered"), "text": result.text, "data": result.data,
                "model": result.model, "cost": result.cost}
    if isinstance(result, Pending):
        return {**base, "status": "waiting_review", "text": "A person must review this first. This page updates by itself.",
                "reason": result.reason}
    if isinstance(result, Unavailable):
        return {**base, "status": "unavailable", "text": "The service is not available right now. Try again later."}
    if isinstance(result, BudgetExhausted):
        return {**base, "status": "budget_limited", "text": "The usage limit was reached."}
    assert isinstance(result, Blocked)
    if result.reason.startswith("rejected:"):
        return {**base, "status": "rejected", "text": f"A reviewer rejected this. {result.reason[9:].strip()}"}
    return {**base, "status": "blocked", "reason": result.reason.split(":", 1)[0], "text": "This request was blocked by the safety rules."}


def create_app(
    pack_dir: str | Path,
    users: Mapping[str, Mapping[str, str]],
    approver_roles: set[str],
    audit_roles: set[str],
    title: str,
    audit_path: str | Path | None = None,
    clock: Callable[[], float] = time.time,
    providers: Any = None,
    subtitle: str = "demo",
) -> FastAPI:
    pack = load_pack(pack_dir)
    gov = Governed(pack, audit_path=audit_path or Path(os.environ.get("AUDIT_PATH") or Path(pack_dir).parent / "audit" / "app.jsonl"),
                   providers=providers, clock=clock)
    queue = gov.pack.services.get("hitl")
    requests: dict[str, dict[str, Any]] = {}
    app = FastAPI(title=title)
    app.state.gov = gov

    def current_user(x_demo_user: str | None = Header(default=None)) -> dict[str, str]:
        u = users.get(x_demo_user or "")
        if not u:
            raise HTTPException(401, "unknown demo user")
        return {"id": x_demo_user, **u}  # type: ignore[dict-item]

    def need(roles: set[str]) -> Callable[..., dict[str, str]]:
        def dep(user: dict[str, str] = Depends(current_user)) -> dict[str, str]:
            if user["role"] not in roles:
                raise HTTPException(403, "your role cannot do this")
            return user

        return dep

    def mode() -> str:
        return "saver" if gov.ledger.mode() in ("saver", "exhausted") else "normal"

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "pack": gov.pack.name, "title": title}

    @app.get("/api/info")
    def info() -> dict[str, Any]:
        return {"title": title, "subtitle": subtitle, "users": [{"id": k, **v} for k, v in users.items()]}

    @app.get("/api/me")
    def me(user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        return {**user, "can": {"approve": user["role"] in approver_roles, "audit": user["role"] in audit_roles}}

    @app.post("/api/ask")
    def ask(body: AskBody, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        if queue:
            queue.sweep()
        r = gov.handle(Request(user["id"], user["role"], body.text))
        requests[r.request_id] = {"user": user["id"], "result": result_to_dict(r)}
        return present(r, mode())

    @app.get("/api/requests/{request_id}")
    def status(request_id: str, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        entry = requests.get(request_id)
        if not entry or entry["user"] != user["id"]:
            raise HTTPException(404, "unknown request")
        result = result_from_dict(entry["result"])
        for _ in range(5):  # follow a chain of holds
            if not (queue and isinstance(result, Pending)):
                break
            try:
                st = queue.get_status(result.request_id, user["id"])
            except (UnknownTicket, NotAllowed):
                break
            if st["state"] == "decided" and st["result"]:
                result = result_from_dict(st["result"])
                continue
            break
        return present(result, mode())

    @app.get("/api/requests/{request_id}/trace")
    def trace(request_id: str, user: dict[str, str] = Depends(current_user)) -> dict[str, Any]:
        entry = requests.get(request_id)
        auditor = user["role"] in audit_roles
        if not auditor and (not entry or entry["user"] != user["id"]):
            raise HTTPException(404, "unknown request")
        chain = explain_chain(gov.audit.read(), request_id)
        if not chain:
            raise HTTPException(404, "unknown request")
        return {"request_id": request_id, "chain": chain if auditor else requester_view(chain)}

    @app.get("/api/approvals")
    def approvals(user: dict[str, str] = Depends(need(approver_roles))) -> list[dict[str, Any]]:
        if not queue:
            return []
        queue.sweep()
        return [{"ticket_id": t.id, "requester": t.requester, "kind": t.kind, "reason": t.reason, "state": t.state.value,
                 "view": t.view, "own": t.requester == user["id"]} for t in queue.list_for(user["id"])]

    @app.post("/api/approvals/{ticket_id}/decision")
    def decide(ticket_id: str, body: DecisionBody, user: dict[str, str] = Depends(need(approver_roles))) -> dict[str, Any]:
        try:
            r = review(gov, ticket_id, user["id"], body.action, body.text, body.reason)
        except UnknownTicket:
            raise HTTPException(404, "unknown ticket") from None
        except NotAllowed as e:
            raise HTTPException(403, f"not allowed: {e.args[0]}") from None
        except AlreadyDecided:
            raise HTTPException(409, "already decided") from None
        except BadDecision as e:
            raise HTTPException(422, str(e)) from None
        return present(r, mode())

    @app.get("/api/audit")
    def audit(limit: int = Query(50, ge=1, le=200), user: dict[str, str] = Depends(need(audit_roles))) -> list[dict[str, Any]]:
        return list(reversed(gov.audit.read()[-limit:]))

    @app.get("/api/audit/verify")
    def verify(user: dict[str, str] = Depends(need(audit_roles))) -> dict[str, Any]:
        v = gov.audit.verify()
        return {"ok": v.ok, "records": v.records, "broken_at": v.broken_at, "reason": v.reason}

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
