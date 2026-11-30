from hypothesis import given, strategies as st

from core.types import Ctx, Request
from core.workflow import State, StepContext, StepSpec, ToolSpec, run

CTX = Ctx(Request("u", "r", "t"), "rid", "p")


def sctx(tools=None):
    return StepContext(CTX, lambda pid, v: "llm", tools or {}, [], [])


def noop(state, ctx):
    return state


def test_runs_in_order_and_records_changes():
    seen = []
    steps = [
        StepSpec("a", lambda s, c: (seen.append("a"), s)[1]),
        StepSpec("b", lambda s, c: (seen.append("b"), s)[1]),
    ]
    sc = sctx()
    out = run(steps, State(), sc, 8)
    assert out.status == "done" and seen == ["a", "b"]
    assert [e["event"] for e in sc.events].count("state_change") == 2


def test_approval_pause():
    def ask(state, ctx):
        state.needs_approval = "needs a human"
        return state

    out = run([StepSpec("a", ask), StepSpec("b", noop)], State(), sctx(), 8)
    assert out.status == "pending" and out.detail == "needs a human"


def test_side_effect_tool_never_runs_and_pauses():
    ran = []
    tools = {"pay": ToolSpec("pay", lambda: ran.append(1), side_effect=True)}
    out = run([StepSpec("a", lambda s, c: (c.tool("pay"), s)[1], allowed_tools=("pay",))], State(), sctx(tools), 8)
    assert out.status == "pending" and ran == []


def test_goto():
    order = []

    def a(s, c):
        order.append("a")
        s.goto = "c"
        return s

    steps = [StepSpec("a", a), StepSpec("b", lambda s, c: (order.append("b"), s)[1]), StepSpec("c", lambda s, c: (order.append("c"), s)[1])]
    run(steps, State(), sctx(), 8)
    assert order == ["a", "c"]


@given(cap=st.integers(1, 10))
def test_step_cap_stops_loops(cap):
    count = []

    def loop(s, c):
        count.append(1)
        s.goto = "loop"
        return s

    out = run([StepSpec("loop", loop)], State(), sctx(), cap)
    assert out.status == "limit" and len(count) == cap


@given(name=st.text(min_size=1, max_size=8), allowed=st.lists(st.text(min_size=1, max_size=8), max_size=3))
def test_unlisted_tool_never_runs(name, allowed):
    ran = []
    tools = {name: ToolSpec(name, lambda: ran.append(1))}
    allowed = [a for a in allowed if a != name]
    out = run([StepSpec("a", lambda s, c: (c.tool(name), s)[1], allowed_tools=tuple(allowed))], State(), sctx(tools), 8)
    assert out.status == "denied" and ran == []
