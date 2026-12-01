"""C1: Request.meta, short labels an app attaches (for example a thread id)."""
import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from core import Answer, Blocked, Governed, Pending, Request, load_pack
from core.types import meta_problem
from plugins.hitl import review

HITL = Path(__file__).parent.parent / "packs" / "hitl_example"


def records(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def gov(tmp_path):
    return Governed(load_pack(HITL), audit_path=tmp_path / "a.jsonl", clock=lambda: 0.0, sleep=lambda s: None)


def test_default_is_empty_and_recorded(gov, tmp_path):
    gov.handle(Request("ana", "operations", "hello"))
    assert records(tmp_path / "a.jsonl")[-1]["meta"] == {}


def test_meta_is_written_to_the_audit(gov, tmp_path):
    gov.handle(Request("ana", "operations", "hello", meta={"thread_id": "t1", "intent": "how_to"}))
    assert records(tmp_path / "a.jsonl")[-1]["meta"] == {"thread_id": "t1", "intent": "how_to"}


@pytest.mark.parametrize("meta", [
    {"Thread": "x"},                      # capital letter in the key
    {"thread_id": "x" * 65},              # value too long: could carry user text
    {"thread_id": 7},                     # not a string
    {f"k{chr(97 + i)}": "v" for i in range(9)},  # too many keys (also bad key chars)
    {"a" * 33: "v"},                      # key too long
    "thread_id=1",                        # not a mapping
])
def test_bad_meta_is_blocked_before_anything_runs(gov, tmp_path, meta):
    r = gov.handle(Request("ana", "operations", "hold and pay", meta=meta))
    assert isinstance(r, Blocked) and r.reason == "bad_meta"
    rec = records(tmp_path / "a.jsonl")[-1]
    assert rec["decision"] == "blocked" and rec["meta"] == {"invalid": True}  # never echo bad values
    assert rec["steps"][0]["event"] == "bad_meta" and rec["tokens_in"] == 0


labels = st.dictionaries(st.from_regex(r"[a-z_]{1,32}", fullmatch=True), st.text(max_size=64), max_size=8)


@given(labels)
def test_property_valid_labels_pass_the_check(meta):
    assert meta_problem(meta) is None


@settings(max_examples=25, deadline=None)
@given(meta=labels)
def test_property_meta_survives_hold_and_resume(tmp_path_factory, meta):
    d = tmp_path_factory.mktemp("m")
    g = Governed(load_pack(HITL), audit_path=d / "a.jsonl", clock=lambda: 0.0, sleep=lambda s: None)
    r = g.handle(Request("ana", "operations", "hold and pay", meta=meta))
    assert isinstance(r, Pending)
    snap = g.pack.services["hitl"].store.get(r.ticket_id).snapshot
    assert snap["request"]["meta"] == meta
    r2 = review(g, r.ticket_id, "diego", "approve")  # first hold: the step; then the tool pauses
    r3 = review(g, r2.ticket_id, "diego", "approve") if isinstance(r2, Pending) else r2
    assert isinstance(r3, Answer)
    resumed = [x for x in records(d / "a.jsonl") if x.get("resumes")]
    assert resumed and all(x["meta"] == meta for x in resumed)


def edit_snapshot(gov, ticket_id, change):
    store = gov.pack.services["hitl"].store
    t = store.get(ticket_id)  # a copy: write it back
    change(t.snapshot["request"])
    store.update(t, t.version)
    return store.get(ticket_id).snapshot["request"]


def test_old_snapshot_without_meta_still_resumes(gov):
    r = gov.handle(Request("ana", "operations", "hold and pay", meta={"thread_id": "t1"}))
    assert "meta" not in edit_snapshot(gov, r.ticket_id, lambda req: req.pop("meta"))  # written before C1
    r2 = review(gov, r.ticket_id, "diego", "approve")
    assert isinstance(r2, (Pending, Answer))


def test_damaged_snapshot_meta_is_refused(gov):
    r = gov.handle(Request("ana", "operations", "hold and pay"))
    bad = edit_snapshot(gov, r.ticket_id, lambda req: req.__setitem__("meta", {"thread_id": "x" * 100}))
    assert len(bad["meta"]["thread_id"]) == 100
    r2 = review(gov, r.ticket_id, "diego", "approve")
    assert isinstance(r2, Blocked) and r2.reason == "stale_snapshot"
