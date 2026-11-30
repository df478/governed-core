"""Whole path with the example pack, including a restart and the SLA clock."""
import shutil
from pathlib import Path

import pytest
import yaml

from core import Answer, Blocked, Governed, PackError, Pending, Request, load_pack
from plugins.hitl import AlreadyDecided, NotAllowed, review

SRC = Path(__file__).parent.parent.parent / "packs" / "hitl_example"
nosleep = lambda s: None
H = 3600.0


def pack_copy(tmp_path, **hitl_changes):
    dst = tmp_path / "pack"
    shutil.copytree(SRC, dst)
    cfg = yaml.safe_load((dst / "config.yaml").read_text())
    cfg["hitl"].update(hitl_changes)
    (dst / "config.yaml").write_text(yaml.safe_dump(cfg))
    return dst


def test_silent_approver_then_backup_decides(tmp_path):
    t = [0.0]
    g = Governed(load_pack(SRC), audit_path=tmp_path / "a.jsonl", clock=lambda: t[0], sleep=nosleep)
    r = g.handle(Request("ana", "ops", "please hold this"))
    q = g.pack.services["hitl"]
    assert q.get_status(r.request_id, "ana")["status"] == "waiting_review"

    t[0] = 1 * H + 5  # primary missed the 1 hour SLA
    q.sweep()
    st = q.get_status(r.request_id, "ana")
    assert st["status"] == "escalated_to_backup" and "elena" in st["assigned_to"]

    out = review(g, r.ticket_id, "elena", "approve")
    assert isinstance(out, Answer)
    assert g.audit.verify().ok
    events = [(x["event"], x["actor"]) for x in g.audit.read() if "event" in x]
    assert ("escalated", "system") in events and ("decided", "elena") in events


def test_overdue_is_never_answered_automatically(tmp_path):
    t = [0.0]
    g = Governed(load_pack(SRC), audit_path=tmp_path / "a.jsonl", clock=lambda: t[0], sleep=nosleep)
    r = g.handle(Request("ana", "ops", "please hold this"))
    t[0] = 100 * H
    g.pack.services["hitl"].sweep()
    s = g.pack.services["hitl"].get_status(r.request_id, "ana")
    assert s["status"] == "overdue" and s["result"] is None
    assert not any(x.get("resumes") for x in g.audit.read())


def test_requester_cannot_review_own_request(tmp_path):
    g = Governed(load_pack(SRC), audit_path=tmp_path / "a.jsonl", sleep=nosleep)
    r = g.handle(Request("diego", "ops", "please hold this"))  # the approver asks the question
    with pytest.raises(NotAllowed):
        review(g, r.ticket_id, "diego", "approve")
    assert not any(x.get("resumes") for x in g.audit.read())


def test_second_review_of_same_ticket_does_not_run_things_twice(tmp_path):
    g = Governed(load_pack(SRC), audit_path=tmp_path / "a.jsonl", sleep=nosleep)
    calls = g.pack.tools["send_payment"].fn.__globals__["CALLS"]
    first = g.handle(Request("ana", "ops", "pay now"))
    review(g, first.ticket_id, "diego", "approve")
    with pytest.raises(AlreadyDecided):
        review(g, first.ticket_id, "diego", "approve")
    assert len(calls) == 1


def test_restart_keeps_tickets_and_resume_still_works(tmp_path):
    pack_dir = pack_copy(tmp_path, store=f"sqlite:{(tmp_path / 'tickets.db').as_posix()}")
    audit = tmp_path / "a.jsonl"
    g1 = Governed(load_pack(pack_dir), audit_path=audit, sleep=nosleep)
    r = g1.handle(Request("ana", "ops", "hold and pay"))
    assert isinstance(r, Pending)
    del g1  # process "restarts"

    g2 = Governed(load_pack(pack_dir), audit_path=audit, sleep=nosleep)
    calls = g2.pack.tools["send_payment"].fn.__globals__["CALLS"]
    mid = review(g2, r.ticket_id, "diego", "approve")
    assert isinstance(mid, Pending) and mid.reason == "tool:send_payment" and calls == []
    final = review(g2, mid.ticket_id, "diego", "approve")
    assert isinstance(final, Answer) and len(calls) == 1
    assert g2.audit.verify().ok


def test_bad_hitl_config_stops_the_pack_at_startup(tmp_path):
    pack_dir = pack_copy(tmp_path, sla_hours=0)
    with pytest.raises(PackError, match="hitl: .*sla_hours"):
        load_pack(pack_dir)


def test_pack_without_hitl_still_returns_pending_with_no_ticket(tmp_path):
    pack_dir = tmp_path / "p"
    shutil.copytree(SRC, pack_dir)
    cfg = yaml.safe_load((pack_dir / "config.yaml").read_text())
    del cfg["hitl"]
    (pack_dir / "config.yaml").write_text(yaml.safe_dump(cfg))
    g = Governed(load_pack(pack_dir), audit_path=tmp_path / "a.jsonl", sleep=nosleep)
    r = g.handle(Request("ana", "ops", "please hold this"))
    assert isinstance(r, Pending) and r.ticket_id is None and r.snapshot["pause"]["step"] == "write"
