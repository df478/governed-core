"""Core side of human review: grants, snapshot, resume, audit."""
from pathlib import Path

import pytest
from hypothesis import given, strategies as st

from core import Answer, Blocked, BudgetExhausted, Governed, Pending, Request, load_pack
from core.types import Ctx, Decision, Unavailable, result_from_dict, result_to_dict
from core.workflow import Grant, NeedsApproval, StepContext, StepSpec, ToolSpec, args_hash
from plugins.hitl import review

PACK = Path(__file__).parent.parent.parent / "packs" / "hitl_example"
CTX = Ctx(Request("u", "r", "t"), "rid", "p")
nosleep = lambda s: None


@pytest.fixture
def gov(tmp_path):
    t = [0.0]
    g = Governed(load_pack(PACK), audit_path=tmp_path / "a.jsonl", clock=lambda: t[0], sleep=nosleep)
    g.t = t
    g.calls = g.pack.tools["send_payment"].fn.__globals__["CALLS"]
    return g


def ask(g, text, user="ana"):
    return g.handle(Request(user, "operations", text))


# -- result dicts -----------------------------------------------------------

results = st.one_of(
    st.builds(Answer, text=st.text(max_size=20), model=st.none() | st.text(max_size=5), tokens_in=st.integers(0, 99),
              tokens_out=st.integers(0, 99), cost=st.floats(0, 10), request_id=st.text(max_size=5)),
    st.builds(Blocked, reason=st.text(max_size=10), request_id=st.text(max_size=5)),
    st.builds(Unavailable, reason=st.text(max_size=10)),
    st.builds(BudgetExhausted, reason=st.text(max_size=10)),
    st.builds(Pending, reason=st.text(max_size=10), state=st.dictionaries(st.text(max_size=4), st.integers(), max_size=3),
              ticket_id=st.none() | st.text(max_size=6)),
)


@given(results)
def test_result_dict_round_trip(r):
    assert result_from_dict(result_to_dict(r)) == r


def test_pending_dict_leaves_out_the_private_snapshot():
    d = result_to_dict(Pending("x", snapshot={"secret": 1}))
    assert "snapshot" not in d


# -- grants -----------------------------------------------------------------

def tool_ctx(calls, **kw):
    def pay(**args):
        calls.append(args)
        return "ok"

    sc = StepContext(CTX, lambda p, v: "x", {"pay": ToolSpec("pay", pay, side_effect=True)}, [], [], **kw)
    sc.step = StepSpec("s", lambda s, c: s, allowed_tools=("pay",))
    return sc


args_st = st.dictionaries(st.text("abc", min_size=1, max_size=3), st.integers(), max_size=3)


@given(args_st)
def test_side_effect_tool_never_runs_without_a_grant(args):
    calls = []
    with pytest.raises(NeedsApproval):
        tool_ctx(calls).tool("pay", **args)
    assert calls == []


@given(args_st)
def test_grant_runs_the_tool_exactly_once(args):
    calls = []
    sc = tool_ctx(calls, grants=[Grant("pay", args_hash("pay", args), "boss")])
    assert sc.tool("pay", **args) == "ok"
    with pytest.raises(NeedsApproval):  # used up
        sc.tool("pay", **args)
    assert calls == [args]
    assert sc.tool_log[0] == {"tool": "pay", "args": args, "approved_by": "boss", "status": "ok"}
    assert sc.tool_log[1]["status"] == "needs_approval"


@given(args_st)
def test_grant_does_not_cover_other_arguments(args):
    calls = []
    sc = tool_ctx(calls, grants=[Grant("pay", args_hash("pay", args), "boss")])
    with pytest.raises(NeedsApproval):
        sc.tool("pay", **{**args, "zzz": 1})
    assert calls == []


def test_tool_gets_approved_by_when_it_asks_for_it():
    seen = []
    sc = StepContext(CTX, lambda p, v: "x", {"pay": ToolSpec("pay", lambda amount, approved_by=None: seen.append(approved_by), True)}, [], [],
                     grants=[Grant("pay", args_hash("pay", {"amount": 1}), "boss")])
    sc.step = StepSpec("s", lambda s, c: s, allowed_tools=("pay",))
    sc.tool("pay", amount=1)
    assert seen == ["boss"] and sc.tool_log[-1]["approved_by"] == "boss"


# -- hold and resume --------------------------------------------------------

def test_held_draft_is_not_returned_to_the_requester(gov):
    r = ask(gov, "please hold this")
    assert isinstance(r, Pending) and r.ticket_id and r.reason == "review:manual"
    assert "draft" not in r.state and "review_view" not in r.state
    assert "Question: please hold this" not in repr(r)


def test_approve_step_hold_gives_the_draft(gov):
    r = ask(gov, "please hold this")
    out = review(gov, r.ticket_id, "diego", "approve")
    assert isinstance(out, Answer) and "Question: please hold this" in out.text
    queue = gov.pack.services["hitl"]
    assert queue.get_status(r.request_id, "ana")["result"]["type"] == "Answer"


def test_correct_replaces_the_text_and_still_redacts_pii(gov):
    r = ask(gov, "please hold this")
    out = review(gov, r.ticket_id, "diego", "correct", text="Use form 7. Mail me at boss@bank.com")
    assert isinstance(out, Answer) and "form 7" in out.text and "boss@bank.com" not in out.text
    rec = [x for x in gov.audit.read() if x.get("resumes")][0]
    assert rec["human"]["corrected"] is True


def test_reject_ends_the_run_and_runs_nothing(gov):
    r = ask(gov, "hold and pay")
    out = review(gov, r.ticket_id, "diego", "reject", reason="not allowed")
    assert out == Blocked("rejected: not allowed", out.request_id)
    assert gov.calls == []
    resumed = [x for x in gov.audit.read() if x.get("resumes")]
    assert [x["decision"] for x in resumed] == ["rejected"] and resumed[0]["human"]["action"] == "reject"


def test_tool_hold_runs_the_tool_once_as_the_approver(gov):
    first = ask(gov, "hold and pay")
    second = review(gov, first.ticket_id, "diego", "approve")  # step hold -> goes on to the payment step
    assert isinstance(second, Pending) and second.reason == "tool:send_payment" and gov.calls == []
    final = review(gov, second.ticket_id, "diego", "approve")
    assert isinstance(final, Answer) and "Payment sent." in final.text
    assert gov.calls == [{"amount": 5, "to": "bob", "approved_by": "diego"}]
    tools = [t for rec in gov.audit.read() for t in rec.get("tools", [])]
    assert [t["status"] for t in tools] == ["needs_approval", "ok"] and tools[-1]["approved_by"] == "diego"


def test_pending_then_approve_equals_the_run_with_no_hold(gov):
    plain = ask(gov, "just a question")
    held = review(gov, ask(gov, "hold: just a question").ticket_id, "diego", "approve")
    assert plain.text.split("Question: ")[0] == held.text.split("Question: ")[0]
    assert isinstance(plain, Answer) and isinstance(held, Answer)


def test_a_tool_hold_cannot_be_corrected(gov):
    r = ask(gov, "pay now")
    assert r.reason == "tool:send_payment"
    queue = gov.pack.services["hitl"]
    from plugins.hitl import BadDecision

    with pytest.raises(BadDecision):
        queue.decide(r.ticket_id, "diego", "correct", text="x")
    assert gov.calls == []


def test_too_many_holds_in_a_chain(gov):
    gov.max_holds = 1
    first = ask(gov, "hold and pay")
    second = review(gov, first.ticket_id, "diego", "approve")
    assert isinstance(second, Blocked) and second.reason == "too_many_holds" and gov.calls == []


def test_stale_snapshot_is_refused_and_audited(gov):
    r = ask(gov, "please hold this")
    snap = gov.pack.services["hitl"].store.get(r.ticket_id).snapshot
    snap["pause"]["step"] = "ghost"
    out = gov.resume(snap, Decision("approve", "diego", r.ticket_id, 1.0))
    assert out.reason == "stale_snapshot"
    assert gov.audit.read()[-1]["resumes"] == r.request_id


def test_snapshot_for_another_pack_is_refused(gov):
    snap = {"v": 1, "pack": "other", "pause": {"step": "write", "next_index": 1}, "request": {}}
    assert gov.resume(snap, Decision("approve", "d", "T", 0.0)).reason == "stale_snapshot"


def test_resume_checks_the_budget(gov):
    r = ask(gov, "please hold this")
    gov.ledger.total = gov.ledger.monthly_usd
    out = review(gov, r.ticket_id, "diego", "approve")
    assert isinstance(out, BudgetExhausted)


def test_resume_does_not_count_toward_the_rate_limit(gov):
    gov.ledger.rate_per_min = 1
    r = ask(gov, "please hold this")
    assert isinstance(review(gov, r.ticket_id, "diego", "approve"), Answer)


def test_snapshot_keeps_redacted_text_only(gov):
    r = ask(gov, "hold: my mail is ana@bank.com")
    snap = gov.pack.services["hitl"].store.get(r.ticket_id).snapshot
    assert "ana@bank.com" not in str(snap) and "REDACTED:email" in snap["request"]["text"]


def test_non_json_state_fails_closed(tmp_path):
    pack = load_pack(PACK)

    def bad(state, ctx):
        state.data["thing"] = object()
        state.needs_approval = "review:x"
        return state

    pack.steps = [StepSpec("bad", bad)]
    g = Governed(pack, audit_path=tmp_path / "a.jsonl", sleep=nosleep)
    r = g.handle(Request("ana", "ops", "hi"))
    assert r == Blocked("hold_failed", r.request_id)
    assert g.pack.services["hitl"].stats()["tickets"]["open"] == 0
    assert g.audit.read()[0]["decision"] == "blocked"


def test_queue_failure_fails_closed(gov):
    def boom(**kw):
        raise RuntimeError("db down")

    gov.pack.services["hitl"].open = boom
    r = ask(gov, "please hold this")
    assert isinstance(r, Blocked) and r.reason == "hold_failed"
    assert "Question" not in repr(r)


def test_audit_links_resume_and_events_and_chain_holds(gov):
    r = ask(gov, "hold and pay")
    s = review(gov, r.ticket_id, "diego", "approve")
    review(gov, s.ticket_id, "diego", "approve")
    recs = gov.audit.read()
    resumed = [x for x in recs if x.get("resumes")]
    assert [x["resumes"] for x in resumed] == [r.request_id, s.request_id]
    assert resumed[0]["human"]["approver"] == "diego" and resumed[0]["human"]["action"] == "approve"
    kinds = [x["event"] for x in recs if "event" in x]
    assert kinds.count("created") == 2 and kinds.count("decided") == 2 and kinds.count("result_attached") == 2
    assert gov.audit.verify().ok
