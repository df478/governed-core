"""Shared builders for the RAG tests."""
import hashlib

from hypothesis import strategies as st

from plugins.rag import AccessContext, HashEmbedder, MemoryStore, Rag, RagConfig, SqliteStore
from plugins.rag.access import AccessPolicy
from plugins.rag.types import Chunk

LEVELS = {"staff": 1, "manager": 2, "admin": 3}
ACCESS_LEVELS = {"public": 0, "internal": 1, "restricted": 2, "secret": 3}
POLICY = AccessPolicy(LEVELS, ACCESS_LEVELS)
ROLES = ["staff", "manager", "admin", "ghost"]
VOCAB = ["leave", "salary", "expense", "audit", "policy", "limit", "approval", "travel", "bonus", "risk"]


def cfg(**kw) -> RagConfig:
    return RagConfig(levels=LEVELS, access_levels=ACCESS_LEVELS, **kw)


def make_chunk(i, text, roles, level="internal", current=True, version="1", tags=None) -> Chunk:
    return Chunk(
        chunk_id=f"D{i}@{version}::0",
        doc_id=f"D{i}",
        title=f"Doc {i}",
        version=version,
        is_current=current,
        text=text,
        owner="o",
        access_level=level,
        allowed_roles=tuple(roles),
        hash_chunk=hashlib.sha256(text.encode()).hexdigest(),
        hash_document="h",
        tags=tags or {},
    )


def load(store, chunks, embedder=None):
    emb = embedder or HashEmbedder()
    for c in chunks:
        store.replace_document(c.doc_key, "fp-" + c.chunk_id, [c], emb.embed([c.search_text]))
    return store


def new_stores():
    return [MemoryStore(), SqliteStore(":memory:")]


def rag_with(chunks, store=None, **kw) -> Rag:
    rag = Rag(cfg(**kw), store or MemoryStore())
    load(rag.store, chunks, rag.embedder)
    return rag


words = st.lists(st.sampled_from(VOCAB), min_size=1, max_size=6).map(" ".join)


@st.composite
def corpora(draw):
    n = draw(st.integers(0, 8))
    out = []
    for i in range(n):
        out.append(
            make_chunk(
                i,
                draw(words),
                draw(st.lists(st.sampled_from(ROLES), unique=True, max_size=4)),
                draw(st.sampled_from(list(ACCESS_LEVELS))),
                draw(st.booleans()),
            )
        )
    return out
