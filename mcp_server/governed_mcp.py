"""Governed Core as an MCP server: Kiro (or any MCP client) asks both apps under the same rules.

    python mcp_server/governed_mcp.py          (stdio; Kiro starts it from .kiro/settings/mcp.json)

Each tool calls the app's own web routes in this process (FastAPI's TestClient), so an agent gets
exactly what a person on the page gets: the same role checks, access filter, budget, human review
and audit record. Nothing is re-implemented here. Standard library only, besides the apps.

Protocol: JSON-RPC 2.0, one message per line on stdin/stdout (MCP stdio transport). Logs go to
stderr only, because stdout carries the protocol.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "app-compliance"), str(ROOT / "app-support")]
def _data_dir() -> Path:
    """Where the apps keep their audit logs and files. Inside the repo when it is writable (a clone);
    in the home folder when it is not (installed as a Kiro Crew app, where the app folder may be read-only)."""
    if os.environ.get("GOVERNED_MCP_DATA"):
        return Path(os.environ["GOVERNED_MCP_DATA"])
    here = ROOT / "audit" / "mcp"
    try:
        here.mkdir(parents=True, exist_ok=True)
        probe = here / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return here
    except OSError:
        return Path.home() / ".governed-core" / "mcp"


DATA = _data_dir()
PROTOCOL = "2025-06-18"
SERVER = {"name": "governed-core", "title": "Governed Core", "version": "0.1.0"}
INSTRUCTIONS = (
    "Two governed AI apps. Pick a demo user first (list_users): the user's role decides what may be read. "
    "ask_compliance answers policy questions with sources; ask_support helps with IT problems in a thread. "
    "A status of waiting_review means a person must approve first: report it, never guess the answer. "
    "explain_request shows the path one request took through the controls; audit_verify checks the log."
)


def log(*a: Any) -> None:
    print("[governed-mcp]", *a, file=sys.stderr, flush=True)


# -- the two apps, loaded on first use ----------------------------------------------------------------

_apps: dict[str, Any] = {}


def app(name: str):
    """(TestClient, FastAPI app) for 'compliance' or 'support'."""
    if name not in ("compliance", "support"):
        raise ToolError("app must be 'compliance' or 'support'")
    if name not in _apps:
        from fastapi.testclient import TestClient

        DATA.mkdir(parents=True, exist_ok=True)
        if name == "compliance":
            os.environ.setdefault("COMPLIANCE_DATA_DIR", str(DATA / "compliance-data"))
            from compliance_app.server import create_app
        else:
            os.environ.setdefault("SUPPORT_DATA_DIR", str(DATA / "support-data"))
            from support_app.server import create_app
        fa = create_app(audit_path=DATA / f"{name}.jsonl", demo_mode=False)
        _apps[name] = (TestClient(fa), fa)
        log(f"loaded the {name} app")
    return _apps[name]


class ToolError(Exception):
    """A problem the caller can fix (bad argument, unknown user). Returned as isError, not a crash."""


def call(name: str, method: str, path: str, user: str | None, body: dict | None = None) -> Any:
    client, _ = app(name)
    headers = {"X-Demo-User": user} if user else {}
    r = client.request(method, path, json=body, headers=headers)
    try:
        data = r.json()
    except ValueError:
        data = {"text": r.text}
    if r.status_code >= 400:
        raise ToolError(f"{r.status_code}: {data.get('detail') if isinstance(data, dict) else data}")
    return data


# -- tools ----------------------------------------------------------------------------------------------

def t_list_users(args: dict) -> Any:
    which = args.get("app") or "both"
    out = {}
    for name in (["compliance", "support"] if which == "both" else [which]):
        out[name] = call(name, "GET", "/api/users", None)
    return out


def t_ask_compliance(args: dict) -> Any:
    return call("compliance", "POST", "/api/ask", _need(args, "user"), {"text": _need(args, "question")})


def t_ask_support(args: dict) -> Any:
    body = {"text": _need(args, "message")}
    if args.get("thread_id"):
        body["thread_id"] = args["thread_id"]
    return call("support", "POST", "/api/chat", _need(args, "user"), body)


def t_open_ticket(args: dict) -> Any:
    return call("support", "POST", "/api/tickets/confirm", _need(args, "user"),
                {"thread_id": _need(args, "thread_id"), "draft_id": _need(args, "draft_id")})


def t_check_request(args: dict) -> Any:
    return call(_need(args, "app"), "GET", f"/api/requests/{_need(args, 'request_id')}", _need(args, "user"))


def t_list_approvals(args: dict) -> Any:
    return call(_need(args, "app"), "GET", "/api/approvals", _need(args, "approver"))


def t_decide(args: dict) -> Any:
    body = {"action": _need(args, "action"), "text": args.get("text"), "reason": args.get("reason")}
    return call(_need(args, "app"), "POST", f"/api/approvals/{_need(args, 'ticket_id')}/decision", _need(args, "approver"), body)


def t_explain_request(args: dict) -> Any:
    return call(_need(args, "app"), "GET", f"/api/requests/{_need(args, 'request_id')}/trace", _need(args, "user"))


def t_audit_verify(args: dict) -> Any:
    _, fa = app(_need(args, "app"))
    v = fa.state.gov.audit.verify()
    return {"ok": v.ok, "records": v.records, "broken_at": v.broken_at, "reason": v.reason}


def _need(args: dict, key: str) -> str:
    v = args.get(key)
    if not isinstance(v, str) or not v.strip():
        raise ToolError(f"'{key}' is required")
    return v


def _schema(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


S = {"type": "string"}
APP = {"type": "string", "enum": ["compliance", "support"]}
USER = {"type": "string", "description": "Demo user id (see list_users). The role decides what may be read."}
TOOLS: dict[str, tuple[Callable[[dict], Any], dict, dict]] = {
    "list_users": (t_list_users, {"description": "Demo users and their roles, per app.", "annotations": {"readOnlyHint": True}},
                   _schema({"app": {"type": "string", "enum": ["compliance", "support", "both"]}}, [])),
    "ask_compliance": (t_ask_compliance, {"description": "Ask a policy question as a demo user. Answers come only from documents that user's role may read, with sources. Risky questions wait for a compliance officer."},
                       _schema({"user": USER, "question": {"type": "string", "maxLength": 4000}}, ["user", "question"])),
    "ask_support": (t_ask_support, {"description": "Send an IT support message as a demo user. Returns steps with sources, a ticket draft, or a held action. Pass thread_id to continue a conversation."},
                    _schema({"user": USER, "message": {"type": "string", "maxLength": 4000}, "thread_id": S}, ["user", "message"])),
    "open_ticket": (t_open_ticket, {"description": "Open a ticket from a draft that ask_support returned (draft_id, thread_id). Only the person who asked can open it."},
                    _schema({"user": USER, "thread_id": S, "draft_id": S}, ["user", "thread_id", "draft_id"])),
    "check_request": (t_check_request, {"description": "Current status of an earlier request (for example after a person decided).", "annotations": {"readOnlyHint": True}},
                      _schema({"app": APP, "user": USER, "request_id": S}, ["app", "user", "request_id"])),
    "list_approvals": (t_list_approvals, {"description": "Items waiting for this approver (compliance: diego, elena; support: lucia, marco).", "annotations": {"readOnlyHint": True}},
                       _schema({"app": APP, "approver": USER}, ["app", "approver"])),
    "decide": (t_decide, {"description": "Approve, correct (with text) or reject (with a reason) a held item. A requester can never approve their own item.", "annotations": {"destructiveHint": True}},
               _schema({"app": APP, "approver": USER, "ticket_id": S, "action": {"type": "string", "enum": ["approve", "correct", "reject"]},
                        "text": S, "reason": S}, ["app", "approver", "ticket_id", "action"])),
    "explain_request": (t_explain_request, {"description": "The path one request took: input checks, budget, cache, search, workflow, model, tools, review, output checks, audit.", "annotations": {"readOnlyHint": True}},
                        _schema({"app": APP, "user": USER, "request_id": S}, ["app", "user", "request_id"])),
    "audit_verify": (t_audit_verify, {"description": "Check the audit log's hash chain. Any edited byte breaks it.", "annotations": {"readOnlyHint": True}},
                     _schema({"app": APP}, ["app"])),
}


def tool_list() -> list[dict]:
    out = []
    for name, (_, meta, schema) in TOOLS.items():
        out.append({"name": name, "description": meta["description"], "inputSchema": schema,
                    **({"annotations": meta["annotations"]} if "annotations" in meta else {})})
    return out


def call_tool(name: str, args: dict) -> dict:
    if name not in TOOLS:
        return {"content": [{"type": "text", "text": f"unknown tool: {name}"}], "isError": True}
    try:
        result = TOOLS[name][0](args or {})
        text = json.dumps(result, ensure_ascii=False, indent=1)
        return {"content": [{"type": "text", "text": text}], "structuredContent": result if isinstance(result, dict) else {"items": result},
                "isError": False}
    except ToolError as e:
        return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    except Exception as e:  # noqa: BLE001 - a bug must not kill the server
        log(traceback.format_exc())
        return {"content": [{"type": "text", "text": f"internal error: {type(e).__name__}"}], "isError": True}


# -- JSON-RPC over stdio ----------------------------------------------------------------------------

def handle(msg: dict) -> dict | None:
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:  # a notification (for example notifications/initialized): no reply
        return None
    if method == "initialize":
        version = params.get("protocolVersion") or PROTOCOL
        result = {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": SERVER, "instructions": INSTRUCTIONS}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tool_list()}
    elif method == "tools/call":
        result = call_tool(params.get("name", ""), params.get("arguments") or {})
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> int:
    log("ready")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            reply = handle(msg) if isinstance(msg, dict) else {"jsonrpc": "2.0", "id": None,
                                                                "error": {"code": -32600, "message": "invalid request"}}
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
