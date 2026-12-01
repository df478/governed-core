"""search_many (multi-query) and min_similarity (meaning search)."""
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from plugins.rag import AccessContext, Evidence, MemoryStore, Rag, RagConfigError
from tests.rag.rag_helpers import ROLES, cfg, corpora, load, make_chunk, rag_with, words


class TableEmbedder:
    """Fake meaning model: texts that contain a key word share one direction."""

    dim = 3
    TOPICS = {"breach": [1.0, 0.0, 0.0], "brecha": [1.0, 0.0, 0.0], "cake": [0.0, 1.0, 0.0]}

    def embed(self, texts):
        out = []
        for t in texts:
            v = next((vec for k, vec in self.TOPICS.items() if k in t.lower()), [0.0, 0.0, 1.0])
            out.append(list(v))
        return out


def test_search_many_with_one_query_equals_search():
    chunks = [make_chunk(i, t, ["staff"]) for i, t in enumerate(["leave policy approval", "travel expense limit"])]
    rag = rag_with(chunks)
    a = rag.search("leave approval", AccessContext("staff"))
    b = rag.search_many(["leave approval"], AccessContext("staff"))
    assert a == b


def test_rewrites_find_what_the_user_words_miss():
    chunks = [make_chunk(0, "travel expense limit per trip", ["staff"])]
    rag = rag_with(chunks, min_coverage=0.5)
    assert not isinstance(rag.search("how much can I spend on a journey", AccessContext("staff")), Evidence)
    found = rag.search_many(["how much can I spend on a journey", "travel expense limit"], AccessContext("staff"))
    assert isinstance(found, Evidence) and found.hits[0].chunk.doc_id == "D0"


def test_audit_counts_queries():
    rag = rag_with([make_chunk(0, "leave policy", ["staff"])])
    audit: dict = {}
    rag.search_many(["leave policy", "leave rules"], AccessContext("staff"), audit=audit)
    assert audit["retrieval"][0]["queries"] == 2


def test_empty_query_list_is_an_error():
    with pytest.raises(ValueError):
        rag_with([]).search_many(["  "], AccessContext("staff"))


@settings(max_examples=60, deadline=None)
@given(corpus=corpora(), role=st.sampled_from(ROLES), qs=st.lists(words, min_size=1, max_size=4))
def test_property_no_wording_leaks_unreadable_chunks(corpus, role, qs):
    """Every rewrite goes through the same filter: nothing unreadable ever comes back."""
    rag = rag_with(corpus, min_coverage=0.0)
    for old in (False, True):
        res = rag.search_many(qs, AccessContext(role), include_old=old)
        if isinstance(res, Evidence):
            assert all(rag.policy.readable(h.chunk, role) for h in res.hits)


def _meaning_rag(min_similarity):
    rag = Rag(cfg(min_coverage=0.5, min_similarity=min_similarity), MemoryStore(), TableEmbedder())
    load(rag.store, [make_chunk(0, "Report a data breach within 24 hours", ["staff"])], rag.embedder)
    return rag


def test_meaning_hit_passes_only_when_min_similarity_is_set():
    q = "¿Cuántas horas para reportar una brecha?"  # shares no words with the English chunk
    assert not isinstance(_meaning_rag(None).search(q, AccessContext("staff")), Evidence)
    found = _meaning_rag(0.45).search(q, AccessContext("staff"))
    assert isinstance(found, Evidence) and found.hits[0].similarity == pytest.approx(1.0)


def test_meaning_does_not_pass_unrelated_questions():
    assert not isinstance(_meaning_rag(0.45).search("chocolate cake recipe", AccessContext("staff")), Evidence)


def test_meaning_never_bypasses_access():
    q = "brecha"
    assert not isinstance(_meaning_rag(0.45).search(q, AccessContext("ghost")), Evidence)


@pytest.mark.parametrize("bad", [0, -0.1, 1.5, "x"])
def test_min_similarity_must_be_in_range(bad):
    from plugins.rag import RagConfig

    with pytest.raises(RagConfigError):
        RagConfig.from_dict({"levels": {"a": 1}, "access_levels": {"p": 0}, "min_similarity": bad})
