"""The queue on its own: routes, decisions, deadlines, stores."""
import threading

import pytest
from hypothesis import given, settings, strategies as st

from core.types import Decision
from plugins.hitl import (
    AlreadyDecided,
    BadDecision,
    HitlConfig,
    HitlConfigError,
    MemoryTicketStore,
    NotAllowed,
    QueueError,
    ReviewQueue,
    SqliteTicketStore,
    TicketState,
    UnknownTicket,
)
from plugins.hitl.store import Conflict

H = 3600.0


def queue(store=None, sla=1, backup_sla=2, backups=("elena",), approvers=("diego",), routes=None, sinks=()):
    now = [0.0]
    cfg = HitlConfig.from_dict(
        {"approvers": list(approvers), "backups": list(backups), "sla_hours": sla, "backup_sla_hours": backup_sla, **({"routes": routes} if routes else {})}
    )
    q = ReviewQueue(cfg, store, clock=lambda: now[0])
    for s in sinks:
        q.set_event_sink(s)
    q.now = now
    return q


def open_one(q, kind="step", reason="review:x", requester="ana", rid="r1"):
    return q.open(request_id=rid, requester=requester, requester_role="ops", kind=kind, reason=reason,
                  view={"draft": "d"}, snapshot={"v": 1})


# -- open and routes ----------------------------------------------------------

def test_open_sets_deadlines_from_config():
    q = queue(sla=1, backup_sla=2)
    t = q.store.get(open_one(q))
    assert (t.due_at, t.backup_due_at, t.state) == (H, 3 * H, TicketState.OPEN)
    assert t.history[0].event == "created"


def test_route_overrides_by_reason_prefix():
    q = queue(routes={"tool": {"approvers": ["zed"], "backups": [], "sla_hours": 0.5}})
    t = q.store.get(open_one(q, kind="tool", reason="tool:pay"))
    assert t.approvers == ("zed",) and t.backups == () and t.due_at == H / 2
    other = q.store.get(open_one(q, rid="r2", reason="conflict:x"))
    assert other.approvers == ("diego",)


def test_no_approver_fails_closed():
    q = queue(approvers=(), routes={"tool": {"approvers": ["zed"]}})
    with pytest.raises(QueueError):
        open_one(q, reason="review:x")


def test_view_and_snapshot_must_be_json_safe():
    q = queue()
    with pytest.raises(QueueError):
        q.open(request_id="r", requester="a", requester_role="r", kind="step", reason="x", view={"o": object()}, snapshot={})


@pytest.mark.parametrize(
    "raw",
    [
        {"approvers": []},
        {"approvers": ["a"], "sla_hours": 0},
        {"approvers": ["a"], "max_holds": 0},
        {"approvers": ["a"], "typo": 1},
        {"approvers": ["a"], "routes": {"x": {"bad": 1}}},
        {"approvers": "diego"},
    ],
)
def test_bad_config_is_refused(raw):
    with pytest.raises(HitlConfigError):
        HitlConfig.from_dict(raw)


# -- decide -------------------------------------------------------------------

def test_requester_cannot_approve_own_ticket():
    q = queue(approvers=("diego", "ana"))
    tid = open_one(q, requester="ana")
    with pytest.raises(NotAllowed) as e:
        q.decide(tid, "ana", "approve")
    assert e.value.args[0] == "self_approval"


def test_stranger_cannot_decide():
    q = queue()
    tid = open_one(q)
    with pytest.raises(NotAllowed):
        q.decide(tid, "mallory", "approve")


def test_backup_may_decide_only_after_escalation():
    q = queue()
    tid = open_one(q)
    with pytest.raises(NotAllowed):
        q.decide(tid, "elena", "approve")
    q.now[0] = 1.5 * H
    q.sweep()
    assert q.decide(tid, "elena", "approve").approver == "elena"


@pytest.mark.parametrize(
    "kind,action,text,reason",
    [("step", "maybe", None, None), ("step", "correct", "  ", None), ("step", "reject", None, " "), ("tool", "correct", "x", None)],
)
def test_bad_decisions(kind, action, text, reason):
    q = queue()
    tid = open_one(q, kind=kind)
    with pytest.raises(BadDecision):
        q.decide(tid, "diego", action, text, reason)
    assert q.store.get(tid).state is TicketState.OPEN


def test_unknown_ticket():
    with pytest.raises(UnknownTicket):
        queue().decide("T-nope", "diego", "approve")


def test_decide_once_only():
    q = queue()
    tid = open_one(q)
    q.decide(tid, "diego", "approve")
    with pytest.raises(AlreadyDecided):
        q.decide(tid, "diego", "reject", reason="late")


@pytest.mark.parametrize("make", [MemoryTicketStore, lambda: SqliteTicketStore(":memory:")])
def test_two_threads_deciding_one_ticket_exactly_one_wins(make):
    q = queue(make(), approvers=("d1", "d2", "d3", "d4"))
    tid = open_one(q)
    wins, losses = [], []
    gate = threading.Barrier(4)

    def go(name):
        gate.wait()
        try:
            wins.append(q.decide(tid, name, "approve"))
        except AlreadyDecided:
            losses.append(name)

    ts = [threading.Thread(target=go, args=(n,)) for n in ("d1", "d2", "d3", "d4")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(wins) == 1 and len(losses) == 3
    assert q.store.get(tid).decision.approver == wins[0].approver


def test_resume_snapshot_only_after_a_decision():
    q = queue()
    tid = open_one(q)
    with pytest.raises(QueueError):
        q.resume_snapshot(tid)
    q.decide(tid, "diego", "approve")
    assert q.resume_snapshot(tid) == {"v": 1}


# -- sweep --------------------------------------------------------------------

def test_timeline_open_escalated_overdue():
    q = queue(sla=1, backup_sla=2)
    tid = open_one(q)
    q.now[0] = H - 1
    assert q.sweep() == []
    q.now[0] = H
    assert [e.event for e in q.sweep()] == ["escalated"]
    q.now[0] = 3 * H
    assert [e.event for e in q.sweep()] == ["overdue"]
    t = q.store.get(tid)
    assert t.state is TicketState.OVERDUE and t.decision is None and t.result is None


def test_no_backups_goes_straight_to_overdue():
    q = queue(backups=())
    tid = open_one(q)
    q.now[0] = H
    assert [e.event for e in q.sweep()] == ["overdue"]
    assert q.store.get(tid).state is TicketState.OVERDUE


def test_overdue_ticket_can_still_be_decided():
    q = queue()
    tid = open_one(q)
    q.now[0] = 10 * H
    q.sweep()
    assert q.decide(tid, "diego", "approve").action == "approve"


def history(q, tid):
    return [(e.event, e.at) for e in q.store.get(tid).history]


@settings(max_examples=60, deadline=None)
@given(
    sla=st.floats(0.1, 5), backup=st.floats(0.1, 5), has_backups=st.booleans(),
    times=st.lists(st.floats(0, 40 * H), min_size=1, max_size=6),
)
def test_history_does_not_depend_on_when_sweeps_run(sla, backup, has_backups, times):
    bk = ("elena",) if has_backups else ()
    a, b = queue(sla=sla, backup_sla=backup, backups=bk), queue(sla=sla, backup_sla=backup, backups=bk)
    ta, tb = open_one(a), open_one(b)
    for t in sorted(times):
        a.sweep(t)
    b.sweep(max(times))
    assert [x for x in history(a, ta) if x[0] != "created"][:] == [x for x in history(b, tb) if x[0] != "created"]
    assert a.store.get(ta).state == b.store.get(tb).state
    assert a.sweep(max(times)) == []  # same time twice: nothing new


@settings(max_examples=40, deadline=None)
@given(times=st.lists(st.floats(0, 50 * H), min_size=1, max_size=8))
def test_a_sweep_never_decides_anything(times):
    q = queue()
    tid = open_one(q)
    for t in times:
        q.sweep(t)
    t = q.store.get(tid)
    assert t.state is not TicketState.DECIDED and t.decision is None and t.result is None


def test_sweep_leaves_decided_tickets_alone():
    q = queue()
    tid = open_one(q)
    q.decide(tid, "diego", "reject", reason="no")
    q.now[0] = 100 * H
    assert q.sweep() == [] and q.store.get(tid).state is TicketState.DECIDED


# -- reading ------------------------------------------------------------------

def test_list_for_hides_snapshot_requester_and_early_backups():
    q = queue()
    open_one(q)
    mine = q.list_for("diego")
    assert len(mine) == 1 and mine[0].snapshot == {} and mine[0].view == {"draft": "d"}
    assert q.list_for("ana") == [] and q.list_for("elena") == []
    q.now[0] = 1.5 * H
    q.sweep()
    assert len(q.list_for("elena")) == 1


def test_status_for_requester_and_parties_only():
    q = queue()
    open_one(q)
    assert q.get_status("r1", "ana")["status"] == "waiting_review"
    assert q.get_status("r1", "diego")["assigned_to"] == ["diego"]
    with pytest.raises(NotAllowed):
        q.get_status("r1", "mallory")
    q.now[0] = 1.5 * H
    q.sweep()
    s = q.get_status("r1", "ana")
    assert s["status"] == "escalated_to_backup" and s["assigned_to"] == ["elena", "diego"]


def test_attach_result_needs_a_decision():
    q = queue()
    tid = open_one(q)
    with pytest.raises(QueueError):
        q.attach_result(tid, {"type": "Answer"})
    q.decide(tid, "diego", "approve")
    q.attach_result(tid, {"type": "Answer", "text": "x"})
    assert q.get_status("r1", "ana")["result"]["text"] == "x"


def test_a_broken_event_sink_does_not_stop_the_queue():
    def boom(ev):
        raise RuntimeError("sink down")

    seen = []
    q = queue(sinks=[boom, seen.append])
    tid = open_one(q)
    q.decide(tid, "diego", "approve")
    assert q.stats()["event_errors"] == 2 and [e.event for e in seen] == ["created", "decided"]
    assert q.stats()["tickets"]["decided"] == 1


# -- stores (same checks for both) --------------------------------------------

@pytest.fixture(params=["memory", "sqlite"])
def store(request):
    return MemoryTicketStore() if request.param == "memory" else SqliteTicketStore(":memory:")


def test_store_insert_get_update_list(store):
    q = queue(store)
    a, b = open_one(q, rid="ra"), open_one(q, rid="rb")
    assert store.get(a).request_id == "ra" and store.get("nope") is None
    assert store.find_by_request("rb").id == b
    t = store.get(a)
    t.state = TicketState.OVERDUE
    store.update(t, 0)
    assert store.get(a).version == 1 and [x.id for x in store.list({TicketState.OVERDUE})] == [a]


def test_store_update_with_old_version_conflicts(store):
    q = queue(store)
    a = open_one(q)
    t1, t2 = store.get(a), store.get(a)
    store.update(t1, 0)
    with pytest.raises(Conflict):
        store.update(t2, 0)


def test_sqlite_tickets_survive_a_restart(tmp_path):
    path = str(tmp_path / "t.db")
    q1 = queue(SqliteTicketStore(path))
    tid = open_one(q1)
    q2 = queue(SqliteTicketStore(path))
    assert q2.store.get(tid).snapshot == {"v": 1}
    assert q2.decide(tid, "diego", "approve").ticket_id == tid
