import math

from hypothesis import given, strategies as st

from plugins.rag import AccessContext, Evidence, HashEmbedder, NoEvidence
from plugins.rag.bm25 import scores
from plugins.rag.fuse import rrf
from rag_helpers import make_chunk, rag_with, words

ids = st.lists(st.sampled_from(list("abcdefgh")), unique=True, max_size=8)


@given(st.lists(ids, min_size=1, max_size=3), st.integers(1, 100))
def test_fused_list_has_no_duplicates(lists, k):
    out = [i for i, _ in rrf(lists, k)]
    assert len(out) == len(set(out)) == len(set().union(*map(set, lists)))


@given(st.lists(ids, min_size=2, max_size=2).filter(lambda ls: all(ls)))
def test_first_in_both_lists_is_first(lists):
    lists = [["z"] + [x for x in l if x != "z"] for l in lists]
    assert rrf(lists)[0][0] == "z"


def test_bm25_prefers_exact_keyword():
    s = scores("POL-001", ["about POL-001 limits", "general text about limits", "nothing here"])
    assert s[0] > s[1] >= 0 and s[2] == 0


def test_bm25_empty():
    assert scores("x", []) == []


def test_hash_embedder_is_stable_and_unit_length():
    a = HashEmbedder().embed(["leave policy days"])[0]
    assert a == HashEmbedder().embed(["leave policy days"])[0]
    assert math.isclose(sum(x * x for x in a), 1.0)
    assert len(HashEmbedder(64).embed(["x"])[0]) == 64


def test_search_finds_the_right_chunk_and_cites_it():
    rag = rag_with(
        [
            make_chunk(1, "Staff receive twenty days of annual leave", ["staff"]),
            make_chunk(2, "Travel expenses need a receipt", ["staff"]),
        ]
    )
    ev = rag.search("how many days of annual leave", AccessContext("staff"))
    assert isinstance(ev, Evidence)
    assert ev.sources[0].doc_id == "D1" and ev.context.startswith("[S1] Doc 1 (v1)")


def test_one_shared_word_is_not_evidence():
    rag = rag_with([make_chunk(1, "Staff receive twenty days of paid leave per calendar year", ["staff"])])
    res = rag.search("What are the salary bands in USD per year", AccessContext("staff"))
    assert res == NoEvidence("weak")


@given(st.lists(words, min_size=1, max_size=6), words)
def test_every_hit_covers_enough_of_the_question(texts, query):
    from plugins.rag import coverage
    from plugins.rag.bm25 import tokenize

    rag = rag_with([make_chunk(i, t, ["staff"]) for i, t in enumerate(texts)], min_score=0, min_coverage=0.5)
    res = rag.search(query, AccessContext("staff"))
    if isinstance(res, Evidence):
        q = set(tokenize(query))
        assert all(coverage(q, h.chunk.text) >= 0.5 for h in res.hits)


def test_tokenizer_drops_filler_and_plural():
    from plugins.rag.bm25 import tokenize

    assert tokenize("The requests of the Staff") == ["request", "staff"]


def test_unrelated_question_gives_no_evidence():
    rag = rag_with([make_chunk(1, "Staff receive twenty days of annual leave", ["staff"])])
    assert isinstance(rag.search("zebra quantum lasagna", AccessContext("staff")), NoEvidence)


@given(st.lists(words, min_size=1, max_size=8), words, st.integers(1, 5))
def test_never_more_than_top_k(texts, query, top_k):
    rag = rag_with([make_chunk(i, t, ["staff"]) for i, t in enumerate(texts)], top_k=top_k, rerank_k=10, min_score=0)
    res = rag.search(query, AccessContext("staff"))
    if isinstance(res, Evidence):
        assert len(res.hits) <= top_k
        assert len({h.chunk.chunk_id for h in res.hits}) == len(res.hits)


def test_reranker_can_reorder():
    class Reverse:
        def rerank(self, query, hits):
            return list(reversed(hits))

    chunks = [make_chunk(1, "leave days policy", ["staff"]), make_chunk(2, "leave days", ["staff"])]
    plain = rag_with(chunks, min_score=0).search("leave days", AccessContext("staff"))
    rag = rag_with(chunks, min_score=0)
    rag.reranker = Reverse()
    flipped = rag.search("leave days", AccessContext("staff"))
    assert [h.chunk.chunk_id for h in flipped.hits] == [h.chunk.chunk_id for h in reversed(plain.hits)]
