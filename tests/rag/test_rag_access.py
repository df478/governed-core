from hypothesis import given, settings, strategies as st

from plugins.rag import AccessContext, Evidence, NoEvidence
from plugins.rag.access import AccessFilter
from rag_helpers import POLICY, ROLES, corpora, load, make_chunk, new_stores, rag_with, words


def test_level_and_role_rules():
    c = make_chunk(1, "x", ["staff", "admin"], "restricted")
    assert POLICY.readable(c, "admin")  # level 3 >= restricted 2
    assert not POLICY.readable(c, "staff")  # listed, but level 1 < 2
    assert not POLICY.readable(c, "manager")  # level ok, not listed
    assert not POLICY.readable(c, "ghost")  # unknown role


def test_unknown_access_level_is_denied():
    assert not POLICY.readable(make_chunk(1, "x", ["admin"], "top-secret"), "admin")


@settings(max_examples=60, deadline=None)
@given(corpus=corpora(), role=st.sampled_from(ROLES), query=words, old=st.booleans())
def test_store_returns_only_readable_chunks(corpus, role, query, old):
    for store in new_stores():
        load(store, corpus)
        bm, vec = store.search(query, __import__("plugins.rag", fromlist=["HashEmbedder"]).HashEmbedder().embed([query])[0],
                               AccessFilter(role, POLICY), old, 20)
        for chunk, _ in bm + vec:
            assert POLICY.readable(chunk, role)
            assert old or chunk.is_current


@settings(max_examples=60, deadline=None)
@given(corpus=corpora(), role=st.sampled_from(ROLES), queries=st.lists(words, min_size=1, max_size=3))
def test_leakage_check_is_always_empty(corpus, role, queries):
    assert rag_with(corpus).leakage_check(queries, AccessContext(role)) == []


@settings(max_examples=40, deadline=None)
@given(corpus=corpora(), query=words)
def test_unknown_role_never_gets_a_hit(corpus, query):
    res = rag_with(corpus).search(query, AccessContext("nobody"))
    assert res == NoEvidence("no_access_or_no_match")


@settings(max_examples=40, deadline=None)
@given(texts=st.lists(words, min_size=0, max_size=5), query=words)
def test_no_access_looks_exactly_like_an_empty_index(texts, query):
    hidden = [make_chunk(i, t, ["admin"], "secret") for i, t in enumerate(texts)]
    seen_by_staff = rag_with(hidden).search(query, AccessContext("staff"))
    empty = rag_with([]).search(query, AccessContext("staff"))
    assert seen_by_staff == empty == NoEvidence("no_access_or_no_match")


def test_old_versions_hidden_unless_asked():
    old = make_chunk(1, "leave days fifteen", ["staff"], current=False, version="1")
    new = make_chunk(1, "leave days twenty", ["staff"], current=True, version="2")
    rag = rag_with([old, new])
    cur = rag.search("leave days", AccessContext("staff"))
    assert isinstance(cur, Evidence) and {h.chunk.version for h in cur.hits} == {"2"}
    both = rag.search("leave days", AccessContext("staff"), include_old=True)
    assert {h.chunk.version for h in both.hits} == {"1", "2"}
