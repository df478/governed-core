"""Core changes the compliance app needs: risk can rise, Answer.data, duration, render, END."""
from pathlib import Path

import pytest
from hypothesis import given, strategies as st

from core import Answer, Blocked, Governed, Request, load_pack
from core.types import Ctx
from core.workflow import END, State, StepContext, StepSpec, run
from plugins.hitl import review

EXAMPLE = Path(__file__).parent.parent / "packs" / "example"
HITL = Path(__file__).parent.parent / "packs" / "hitl_example"
CTX = Ctx(Request("u", "r", "t"), "rid", "p")


def gov_with(tmp_path, steps, pack_dir=EXAMPLE):
    pack = load_pack(pack_dir)
    pack.steps = steps
    return Governed(pack, audit_path=tmp_path / "a.jsonl", sleep=lambda s: None)


# -- raise_risk ---------------------------------------------------------------

@given(st.lists(st.sampled_from(["low", "medium", "high"]), max_size=8))
def test_risk_never_goes_down(levels):
    sc = StepContext(CTX, lambda p, v: "", {}, [], [])
    seen = [sc.risk]
    for lv in levels:
        seen.append(sc.raise_risk(lv))
    order = ["low", "medium", "high"]
    assert [order.index(x) for x in seen] == sorted(order.index(x) for x in seen)


def test_unknown_risk_level_is_refused():
    with pytest.raises(ValueError):
        StepContext(CTX, lambda p, v: "", {}, [], []).raise_risk("extreme")


def test_router_uses_the_raised_risk(tmp_path):
    def step(state, ctx):
        ctx.raise_risk("high")
        state.output = ctx.llm("answer.v1", question="q")
        return state

    g = gov_with(tmp_path, [StepSpec("s", step)])
    r = g.handle(Request("ana", "ops", "hi", risk="low"))
    assert r.model == "fake-large"
    rec = g.audit.read()[0]
    assert (rec["risk_initial"], rec["risk"]) == ("low", "high")
    assert {"event": "risk_raised", "from": "low", "to": "high"} in rec["steps"]


# -- Answer.data, decision name, duration, render ------------------------------

def test_answer_carries_result_data_and_final_risk(tmp_path):
    def step(state, ctx):
        state.data["result"] = {"status": "answered", "sources": [1]}
        state.output = "ok"
        return state

    r = gov_with(tmp_path, [StepSpec("s", step)]).handle(Request("ana", "ops", "hi"))
    assert r.data == {"status": "answered", "sources": [1], "risk": "low"}


def test_a_step_can_name_the_audit_decision(tmp_path):
    def step(state, ctx):
        state.data["audit_decision"] = "abstained"
        state.output = "no evidence"
        return state

    g = gov_with(tmp_path, [StepSpec("s", step)])
    g.handle(Request("ana", "ops", "hi"))
    assert g.audit.read()[0]["decision"] == "abstained"


def test_duration_is_recorded(tmp_path):
    g = gov_with(tmp_path, [StepSpec("s", lambda s, c: State(output="ok"))])
    g.handle(Request("ana", "ops", "hi"))
    assert isinstance(g.audit.read()[0]["duration_ms"], int) and g.audit.read()[0]["duration_ms"] >= 0


def test_render_makes_no_model_call_but_is_audited(tmp_path):
    def step(state, ctx):
        state.output = ctx.render("answer.v1", question="fixed text")
        return state

    g = gov_with(tmp_path, [StepSpec("s", step)])
    r = g.handle(Request("ana", "ops", "hi"))
    rec = g.audit.read()[0]
    assert "fixed text" in r.text and rec["tokens_in"] == 0 and rec["model"] is None
    assert rec["prompts"] == [{"name": "answer.v1", "version": "1"}]


# -- END ----------------------------------------------------------------------

def test_goto_end_finishes_the_run():
    seen = []
    def a(s, c):
        seen.append("a")
        s.goto = END
        return s
    steps = [StepSpec("a", a), StepSpec("b", lambda s, c: (seen.append("b"), s)[1])]
    out = run(steps, State(), StepContext(CTX, lambda p, v: "", {}, [], []), 8)
    assert out.status == "done" and seen == ["a"]


def test_a_hold_with_end_resumes_to_the_end(tmp_path):
    def hold(state, ctx):
        state.data["draft"] = "final text"
        state.needs_approval = "review:x"
        state.goto = END
        return state

    ran = []
    g = gov_with(tmp_path, [StepSpec("hold", hold), StepSpec("after", lambda s, c: (ran.append(1), s)[1])], HITL)
    r = g.handle(Request("ana", "ops", "hi"))
    out = review(g, r.ticket_id, "diego", "approve")
    assert isinstance(out, Answer) and out.text == "final text" and ran == []
    assert out.data["human"] == {"approver": "diego", "action": "approve"}


# -- queue_manual -------------------------------------------------------------

def test_manual_ticket_is_answered_by_hand(tmp_path):
    g = gov_with(tmp_path, [StepSpec("s", lambda s, c: State(output="x"))], HITL)
    req = Request("ana", "ops", "my mail is ana@bank.com, help")
    tid = g.queue_manual(req, "rid-1", "budget:manual", {"question": "help"})
    snap = g.pack.services["hitl"].store.get(tid).snapshot
    assert "ana@bank.com" not in str(snap)
    out = review(g, tid, "diego", "correct", text="Call the helpdesk.")
    assert isinstance(out, Answer) and out.text == "Call the helpdesk."


def test_manual_ticket_cannot_be_approved_into_an_answer(tmp_path):
    g = gov_with(tmp_path, [StepSpec("s", lambda s, c: State(output="x"))], HITL)
    tid = g.queue_manual(Request("ana", "ops", "help"), "rid-1", "budget:manual", {})
    out = review(g, tid, "diego", "approve")
    assert isinstance(out, Blocked) and out.reason == "no_output"


def test_manual_ticket_without_a_queue_returns_none(tmp_path):
    g = gov_with(tmp_path, [StepSpec("s", lambda s, c: State(output="x"))])
    assert g.queue_manual(Request("ana", "ops", "help"), "r", "budget:manual", {}) is None
