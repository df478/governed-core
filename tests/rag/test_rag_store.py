"""One suite, run against every Store implementation."""
import pytest

from plugins.rag import HashEmbedder, MemoryStore, SqliteStore
from plugins.rag.access import AccessFilter
from rag_helpers import POLICY, make_chunk

EMB = HashEmbedder()


@pytest.fixture(params=["memory", "sqlite"])
def store(request):
    return MemoryStore() if request.param == "memory" else SqliteStore(":memory:")


def put(store, chunk, fp="fp"):
    store.replace_document(chunk.doc_key, fp, [chunk], EMB.embed([chunk.text]))


def find(store, q, role="staff", old=False):
    bm, vec = store.search(q, EMB.embed([q])[0], AccessFilter(role, POLICY), old, 10)
    return bm, vec


def test_replace_swaps_all_chunks_at_once(store):
    a1 = make_chunk(1, "alpha one", ["staff"])
    store.replace_document(a1.doc_key, "v1", [a1], EMB.embed([a1.text]))
    a2 = make_chunk(1, "beta two", ["staff"])
    store.replace_document(a2.doc_key, "v2", [a2], EMB.embed([a2.text]))
    assert store.count() == 1 and store.fingerprints() == {"D1@1": "v2"}
    assert find(store, "alpha")[0] == []


def test_delete(store):
    put(store, make_chunk(1, "alpha", ["staff"]))
    store.delete_document("D1@1")
    assert store.count() == 0 and store.fingerprints() == {}


def test_length_mismatch_is_rejected(store):
    with pytest.raises(ValueError):
        store.replace_document("k", "f", [make_chunk(1, "x", ["staff"])], [])


def test_chunk_roundtrip_keeps_fields(store):
    c = make_chunk(1, "alpha", ["staff", "admin"], tags={"topic": "t"})
    put(store, c)
    got = find(store, "alpha")[0][0][0]
    assert got == c


def test_filter_runs_before_scoring(store):
    # A hidden chunk full of the query word must not change what a staff user sees,
    # including the BM25 statistics (which would shift if hidden text were counted).
    visible = make_chunk(1, "alpha beta", ["staff"])
    put(store, visible)
    before = find(store, "alpha")[0][0][1]
    for i in range(2, 8):
        put(store, make_chunk(i, "alpha alpha alpha", ["admin"], "secret"))
    after = find(store, "alpha")[0][0][1]
    assert before == after
