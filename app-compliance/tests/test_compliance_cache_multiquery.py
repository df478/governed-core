"""Answer cache and multi-query inside the compliance workflow."""
import pytest

from conftest import lines
from core import Answer, Pending, Request
from core.providers import FakeProvider
from core.types import Response
from plugins.rag.extractive import ExtractiveProvider

BREACH = "How many hours do I have to report a suspected breach?"
REGULATOR = "Must I report a suspected breach to the regulator?"


class Rewriter(ExtractiveProvider):
    """Answers like the demo model, and rewrites questions when asked to."""

    def __init__(self, name, rewrites=("time limit to notify an incident",), fail=False):
        super().__init__(name, max_sentences=2)
        self.rewrites, self.fail, self.rewrite_calls = rewrites, fail, 0

    def complete(self, prompt, max_tokens, timeout_s):
        if "Rewrite the question" in prompt:
            self.rewrite_calls += 1
            if self.fail:
                from core.providers import ProviderError

                raise ProviderError("down")
            return Response("\n".join(f"{i + 1}. {r}" for i, r in enumerate(self.rewrites)), 5, 5, self.name)
        return super().complete(prompt, max_tokens, timeout_s)


def ask(g, text, user="ana", role="operations"):
    return g.handle(Request(user, role, text))


# -- cache ---------------------------------------------------------------------------------------


def test_second_same_question_same_role_comes_from_cache(make_gov, tmp_path):
    g = make_gov()
    a = ask(g, BREACH, user="ana")
    b = ask(g, BREACH, user="otto")  # another person, same role
    assert isinstance(a, Answer) and isinstance(b, Answer)
    assert not a.data.get("cached") and b.data["cached"] is True
    assert b.text == a.text and b.model is None and b.cost == 0
    rec = lines(tmp_path / "audit.jsonl")[-1]
    assert rec["cache"]["hit"] is True and rec["tokens_in"] == 0


def test_other_role_never_gets_the_cached_answer(make_gov):
    g = make_gov()
    ask(g, BREACH, role="operations")
    other = ask(g, BREACH, user="bruno", role="finance")
    assert not other.data.get("cached")


def test_held_answers_are_never_cached(make_gov):
    g = make_gov()
    assert isinstance(ask(g, REGULATOR), Pending)
    assert isinstance(ask(g, REGULATOR, user="otto"), Pending)  # held again, not served from cache
    assert g.pack.services["cache"].size() == 0


def test_changed_document_clears_cached_answers(make_gov):
    g = make_gov()
    ask(g, BREACH)
    store = g.pack.services["rag"].store
    key = next(iter(store.fingerprints()))
    chunks_vecs = store._docs[key]
    store.replace_document(key, "changed", chunks_vecs[1], chunks_vecs[2])  # same text, new fingerprint
    again = ask(g, BREACH, user="otto")
    assert isinstance(again, Answer) and not again.data.get("cached")


def test_pack_without_cache_still_works(make_gov):
    def drop(pack):
        pack.services.pop("cache", None)

    g = make_gov(pack_mutator=drop)
    assert not ask(g, BREACH).data.get("cached") and not ask(g, BREACH).data.get("cached")


# -- multi-query ---------------------------------------------------------------------------------


def providers(**kw):
    return {"claude-haiku": Rewriter("claude-haiku", **kw), "claude-sonnet": Rewriter("claude-sonnet", **kw)}


def test_multi_query_off_by_default_with_the_demo_model(make_gov, tmp_path, monkeypatch):
    monkeypatch.delenv("COMPLIANCE_MULTI_QUERY", raising=False)
    monkeypatch.delenv("COMPLIANCE_LLM", raising=False)
    p = providers()
    ask(make_gov(p), BREACH)
    assert p["claude-haiku"].rewrite_calls == 0
    assert lines(tmp_path / "audit.jsonl")[-1]["retrieval"][0]["queries"] == 1


def test_multi_query_searches_with_rewrites_and_records_them(make_gov, tmp_path, monkeypatch):
    monkeypatch.setenv("COMPLIANCE_MULTI_QUERY", "2")
    p = providers(rewrites=("deadline to notify a data incident", "breach notification hours"))
    r = ask(make_gov(p), BREACH)
    assert isinstance(r, Answer)
    rec = lines(tmp_path / "audit.jsonl")[-1]
    assert rec["multi_query"] == ["deadline to notify a data incident", "breach notification hours"]
    assert rec["retrieval"][0]["queries"] == 3
    assert "multiquery.v1" in [x["name"] for x in rec["prompts"]]


def test_multi_query_failure_falls_back_to_the_question(make_gov, tmp_path, monkeypatch):
    monkeypatch.setenv("COMPLIANCE_MULTI_QUERY", "3")
    r = ask(make_gov(providers(fail=True)), BREACH)
    assert isinstance(r, Answer) and r.data["sources"]
    rec = lines(tmp_path / "audit.jsonl")[-1]
    assert rec["multi_query"] == [] and rec["retrieval"][0]["queries"] == 1


def test_multi_query_rescues_a_question_in_other_words(make_gov, monkeypatch):
    """Word search alone abstains on a synonym question; a rewrite in policy words finds it."""
    q = "Can I take a present from a customer?"
    monkeypatch.setenv("COMPLIANCE_MULTI_QUERY", "0")
    assert ask(make_gov(providers()), q).data["status"] == "abstained"
    monkeypatch.setenv("COMPLIANCE_MULTI_QUERY", "1")
    r = ask(make_gov(providers(rewrites=("May I accept a gift from a client?",))), q)
    assert isinstance(r, Answer) and r.data["status"] == "answered"
    assert "POL-GIFT-003" in {s["doc_id"] for s in r.data["sources"]}


def test_multi_query_never_shows_hidden_documents(make_gov, monkeypatch):
    """A rewrite that names a hidden topic still goes through the role's access filter."""
    monkeypatch.setenv("COMPLIANCE_MULTI_QUERY", "1")
    p = providers(rewrites=("AML transaction monitoring thresholds",))
    r = ask(make_gov(p), "What are the monitoring thresholds?", user="bruno", role="finance")
    ids = {s["doc_id"] for s in (r.data.get("sources") or [])} if isinstance(r, Answer) else set()
    assert "POL-AML-004" not in ids
