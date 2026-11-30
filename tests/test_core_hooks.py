"""RAG task 1: services and audit extras reach the step and the audit line."""
from pathlib import Path

import pytest

from core import Governed, Request, load_pack
from core.workflow import StepSpec

EXAMPLE = Path(__file__).parent.parent / "packs" / "example"


def make(tmp_path, fn, services=None):
    pack = load_pack(EXAMPLE)
    pack.steps = [StepSpec("x", fn)]
    pack.services = services or {}
    return Governed(pack, audit_path=tmp_path / "a.jsonl", sleep=lambda s: None)


def test_step_reads_service(tmp_path):
    seen = []

    def step(state, ctx):
        seen.append(ctx.service("thing"))
        state.output = "ok"
        return state

    g = make(tmp_path, step, {"thing": 42})
    g.handle(Request("u", "r", "hi"))
    assert seen == [42]


def test_missing_service_is_a_clear_error(tmp_path):
    def step(state, ctx):
        ctx.service("rag")
        return state

    g = make(tmp_path, step)
    r = g.handle(Request("u", "r", "hi"))
    assert r.reason == "internal_error"
    assert "service not configured" in g.audit.read()[0]["steps"][-1]["message"]


def test_extra_lands_in_audit_line_and_chain_holds(tmp_path):
    def step(state, ctx):
        ctx.extra["documents"] = [{"doc_id": "D1", "chunk_id": "D1::0", "score": 0.5}]
        state.output = "ok"
        return state

    g = make(tmp_path, step)
    g.handle(Request("u", "r", "hi"))
    rec = g.audit.read()[0]
    assert rec["documents"][0]["doc_id"] == "D1"
    assert "extra" not in rec
    assert g.audit.verify().ok


def test_extra_cannot_overwrite_core_fields(tmp_path):
    def step(state, ctx):
        ctx.extra["decision"] = "forged"
        state.output = "ok"
        return state

    g = make(tmp_path, step)
    g.handle(Request("u", "r", "hi"))
    assert g.audit.read()[0]["decision"] == "answered"
