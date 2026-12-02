import pytest
from fastapi.testclient import TestClient

from conftest import PACK_DIR
from support_app.server import create_app


@pytest.fixture
def client(tmp_path, clock):
    return TestClient(create_app(PACK_DIR, tmp_path / "audit.jsonl", demo_mode=True, clock=clock))


def as_(user):
    return {"X-Demo-User": user}


def chat(client, user, text, thread_id=None):
    return client.post("/api/chat", json={"text": text, "thread_id": thread_id}, headers=as_(user))


@pytest.mark.parametrize("path,allowed,denied", [
    ("/api/queue", "sofia", "ana"),
    ("/api/approvals", "lucia", "sofia"),
    ("/api/audit", "ivan", "sofia"),
    ("/api/ops/summary", "lucia", "ana"),
])
def test_role_matrix(client, path, allowed, denied):
    assert client.get(path, headers=as_(allowed)).status_code == 200
    assert client.get(path, headers=as_(denied)).status_code == 403


def test_no_user_no_access(client):
    assert client.post("/api/chat", json={"text": "hi"}).status_code == 401


def test_thread_flow_and_confirm(client):
    r1 = chat(client, "ana", "My VPN keeps disconnecting, how do I fix it?").json()
    assert r1["data"]["kind"] == "steps"
    tid = r1["thread_id"]
    r2 = chat(client, "ana", "It still fails", tid).json()
    assert r2["data"]["kind"] == "ticket_draft" and r2["data"]["ticket_draft"]["steps_tried"]
    c = client.post("/api/tickets/confirm", json={"thread_id": tid, "draft_id": r2["data"]["draft_id"],
                                                  "title": "VPN drops every few minutes"}, headers=as_("ana")).json()
    assert c["data"]["kind"] == "ticket_opened"
    mine = client.get("/api/my-tickets", headers=as_("ana")).json()
    assert mine[0]["title"] == "VPN drops every few minutes" and mine[0]["id"] == c["data"]["ticket_id"]
    assert client.get("/api/my-tickets", headers=as_("pablo")).json() == []
    turns = client.get(f"/api/threads/{tid}", headers=as_("ana")).json()["turns"]
    assert [t["role"] for t in turns] == ["user", "assistant", "user", "assistant", "assistant"]  # confirm is a button
    assert turns[-1]["kind"] == "ticket_opened"


def test_other_users_thread_is_404_everywhere(client):
    tid = chat(client, "ana", "My printer does not print").json()["thread_id"]
    assert client.get(f"/api/threads/{tid}", headers=as_("pablo")).status_code == 404
    assert client.get("/api/threads/nope", headers=as_("pablo")).status_code == 404
    assert chat(client, "pablo", "it still fails", tid).status_code == 404


def test_confirm_rejects_an_invalid_edit_and_someone_elses_draft(client):
    tid = chat(client, "ana", "The CRM is down for everyone").json()["thread_id"]
    draft_id = client.get(f"/api/threads/{tid}", headers=as_("ana")).json()["turns"][-1]["data"]["draft_id"]
    bad = client.post("/api/tickets/confirm", json={"thread_id": tid, "draft_id": draft_id, "title": "x"}, headers=as_("ana"))
    assert bad.status_code == 422
    other = client.post("/api/tickets/confirm", json={"thread_id": tid, "draft_id": draft_id}, headers=as_("pablo"))
    assert other.status_code == 404


def test_access_request_approval_over_http(client):
    r = chat(client, "ana", "Give me read access to the CRM").json()
    assert r["status"] == "waiting_review" and "draft" not in str(r["data"])
    items = client.get("/api/approvals", headers=as_("lucia")).json()
    assert items[0]["view"]["tool"] == "grant_access" and items[0]["view"]["args"]["system"] == "CRM"
    d = client.post(f"/api/approvals/{items[0]['ticket_id']}/decision", json={"action": "approve"}, headers=as_("lucia"))
    assert d.json()["data"]["kind"] == "action_done"
    status = client.get(f"/api/requests/{r['request_id']}", headers=as_("ana")).json()
    assert status["data"]["kind"] == "action_done"
    assert client.get(f"/api/requests/{r['request_id']}", headers=as_("pablo")).status_code == 404


def test_queue_marks_old_p1_tickets(client, clock):
    tid = chat(client, "ana", "The CRM is down for everyone").json()["thread_id"]
    draft_id = client.get(f"/api/threads/{tid}", headers=as_("ana")).json()["turns"][-1]["data"]["draft_id"]
    client.post("/api/tickets/confirm", json={"thread_id": tid, "draft_id": draft_id}, headers=as_("ana"))
    assert client.get("/api/queue", headers=as_("sofia")).json()[0]["late"] is False
    clock.advance(1.5)
    assert client.get("/api/queue", headers=as_("sofia")).json()[0]["late"] is True


def test_ops_counts(client):
    chat(client, "ana", "My VPN keeps disconnecting, how do I fix it?")
    s = client.get("/api/ops/summary", headers=as_("lucia")).json()
    assert s["requests"] == 1 and s["threads"] == 1 and s["by_intent"]


def test_page_never_parses_server_text_as_markup():
    from pathlib import Path

    js = (Path(__file__).resolve().parent.parent / "support_app" / "static" / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "outerHTML" not in js and "insertAdjacentHTML" not in js


def test_page_and_health(client):
    assert "Support Copilot" in client.get("/").text
    h = client.get("/health").json()
    assert h["ok"] and h["model_mode"].startswith("extractive")


def test_trace_of_a_held_action_then_its_resume(client):
    r = chat(client, "ana", "Give me read access to the CRM").json()
    before = client.get(f"/api/requests/{r['request_id']}/trace", headers=as_("ana")).json()
    tool = [s for s in before["chain"][0]["stages"] if s["key"] == "tool"][0]
    assert tool["status"] == "wait" and "PROC-ACC-006" not in str(before)
    items = client.get("/api/approvals", headers=as_("lucia")).json()
    client.post(f"/api/approvals/{items[0]['ticket_id']}/decision", json={"action": "approve"}, headers=as_("lucia"))
    after = client.get(f"/api/requests/{r['request_id']}/trace", headers=as_("ana")).json()
    assert len(after["chain"]) == 2 and after["chain"][1]["stages"][0]["detail"].startswith("lucia chose approve")
    assert client.get(f"/api/requests/{r['request_id']}/trace", headers=as_("pablo")).status_code == 404
