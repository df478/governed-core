"""Answer cache: scopes never mix, a new document version misses, time-to-live, size limit."""
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from plugins.cache import CacheConfigError, SemanticCache, build_cache
from plugins.rag.embed import HashEmbedder


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def make(**kw):
    clock = Clock()
    return SemanticCache(HashEmbedder().embed, clock=clock, **kw), clock


def test_same_question_same_scope_hits():
    c, _ = make()
    c.store("How many leave days?", "staff", "v1", {"text": "20"})
    hit = c.lookup("How many leave days?", "staff", "v1")
    assert hit and hit.value == {"text": "20"} and hit.similarity == pytest.approx(1.0)
    assert c.stats.as_dict()["hits"] == 1


def test_other_scope_never_hits():
    c, _ = make()
    c.store("salary bands", "admin", "v1", "secret")
    assert c.lookup("salary bands", "staff", "v1") is None


def test_new_document_version_misses_and_drops():
    c, _ = make()
    c.store("leave days", "staff", "v1", "20")
    assert c.lookup("leave days", "staff", "v2") is None
    assert c.size() == 0


def test_ttl_expires():
    c, clock = make(ttl_s=60)
    c.store("leave days", "staff", "v1", "20")
    clock.now += 61
    assert c.lookup("leave days", "staff", "v1") is None


def test_different_question_misses():
    c, _ = make()
    c.store("leave days per year", "staff", "v1", "20")
    assert c.lookup("travel expense limit", "staff", "v1") is None


def test_max_entries_drops_oldest():
    c, _ = make(max_entries=2)
    for q in ("alpha one", "beta two", "gamma three"):
        c.store(q, "s", "v", q)
    assert c.size() == 2 and c.lookup("alpha one", "s", "v") is None


def test_invalidate_doc():
    c, _ = make()
    c.store("leave days", "staff", "v1", "20", doc_ids=["HR-1"])
    c.store("travel limit", "staff", "v1", "500", doc_ids=["FIN-2"])
    assert c.invalidate_doc("HR-1") == 1
    assert c.lookup("leave days", "staff", "v1") is None and c.lookup("travel limit", "staff", "v1")


@settings(max_examples=80, deadline=None)
@given(st.lists(st.tuples(st.sampled_from(["staff", "admin", "ops"]), st.sampled_from(["leave", "salary", "travel"])), max_size=12),
       st.sampled_from(["staff", "admin", "ops"]), st.sampled_from(["leave", "salary", "travel"]))
def test_property_a_hit_always_comes_from_the_same_scope(stored, scope, q):
    c, _ = make()
    for s, text in stored:
        c.store(text, s, "v", {"scope": s})
    hit = c.lookup(q, scope, "v")
    if hit:
        assert hit.value["scope"] == scope


def test_config_checks():
    with pytest.raises(CacheConfigError):
        build_cache({"nope": 1}, lambda d: None)
    with pytest.raises(CacheConfigError):
        build_cache({}, lambda d: None, rag=None)  # embedder "rag" needs the rag plugin
    with pytest.raises(CacheConfigError):
        SemanticCache(HashEmbedder().embed, threshold=0)
    assert build_cache({"embedder": "hash"}, lambda d: None).threshold == 0.95
