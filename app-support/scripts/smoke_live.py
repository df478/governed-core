"""Start the real server in this process on a free local socket, walk a few flows over HTTP, then stop.

    python scripts/smoke_live.py        (run from the app-support folder)

It proves the app starts and the page and API answer. It does not open a browser.
"""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

tmp = tempfile.mkdtemp()
os.environ.update(DEMO_MODE="1", AUDIT_PATH=f"{tmp}/audit.jsonl", SUPPORT_DATA_DIR=f"{tmp}/data")

import uvicorn  # noqa: E402

from support_app.server import create_app  # noqa: E402


def free_socket() -> socket.socket:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    return s


def call(base: str, path: str, user: str | None = None, body: dict | None = None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json", **({"X-Demo-User": user} if user else {})})
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read()
        return r.status, (json.loads(raw) if r.headers.get_content_type() == "application/json" else raw.decode())


def main() -> int:
    sock = free_socket()
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(create_app(), log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    ok = True

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))

    status, page = call(base, "/")
    check("page loads", status == 200 and "Support Copilot" in page)
    status, js = call(base, "/static/app.js")
    check("script loads", status == 200 and "api/chat" in js)
    _, a = call(base, "/api/chat", "ana", {"text": "My VPN keeps disconnecting, how do I fix it?"})
    check("steps with a source", a["data"].get("kind") == "steps" and a["data"]["sources"][0]["doc_id"] == "PROC-VPN-001", str(a)[:200])
    _, b = call(base, "/api/chat", "ana", {"text": "It still fails", "thread_id": a["thread_id"]})
    check("follow-up gives a draft with steps tried", b["data"].get("kind") == "ticket_draft" and b["data"]["ticket_draft"]["steps_tried"])
    _, c = call(base, "/api/tickets/confirm", "ana", {"thread_id": a["thread_id"], "draft_id": b["data"]["draft_id"]})
    check("ticket opened", c["data"].get("kind") == "ticket_opened")
    _, q = call(base, "/api/queue", "sofia")
    check("ticket in the queue", q and q[0]["id"] == c["data"]["ticket_id"])
    _, d = call(base, "/api/chat", "ana", {"text": "Give me admin access on the production database"})
    check("access request held", d["status"] == "waiting_review")
    _, rows = call(base, "/api/approvals", "lucia")
    _, done = call(base, f"/api/approvals/{rows[0]['ticket_id']}/decision", "lucia", {"action": "approve"})
    check("lead approves, action runs once", done["data"].get("kind") == "action_done")
    _, v = call(base, "/api/audit/verify", "lucia")
    check("audit chain verifies", v["ok"] and v["records"] >= 5, str(v))
    server.should_exit = True
    thread.join(timeout=10)
    print("\nALL GOOD" if ok else "\nSOMETHING FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
