import random
import shutil
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from plugins.rag import AccessContext, Evidence, HashEmbedder, MemoryStore, Rag, SqliteStore
from rag_helpers import cfg

DOCS = Path(__file__).parent.parent.parent / "packs" / "rag_example" / "docs"


def doc(doc_id, version="1", body="Some text here.", roles="[staff]", level="internal", current="true", extra=""):
    return (
        f'---\ndoc_id: {doc_id}\ntitle: T {doc_id}\nversion: "{version}"\nis_current: {current}\n'
        f"owner: o\naccess_level: {level}\nallowed_roles: {roles}\n{extra}---\n{body}\n"
    )


def put(folder: Path, name: str, text: str):
    (folder / name).write_text(text, encoding="utf-8")


def fresh(store=None):
    return Rag(cfg(), store or MemoryStore())


def test_example_corpus_loads_clean(tmp_path):
    r = fresh().ingest(DOCS)
    assert r.rejected == [] and len(r.added) == 5


def test_second_run_skips_everything(tmp_path):
    rag = fresh()
    rag.ingest(DOCS)
    again = rag.ingest(DOCS)
    assert again.added == again.updated == again.removed == [] and len(again.skipped) == 5


def test_change_removal_and_new_file(tmp_path):
    put(tmp_path, "a.md", doc("A", body="first"))
    put(tmp_path, "b.md", doc("B", body="second"))
    rag = fresh()
    rag.ingest(tmp_path)
    put(tmp_path, "a.md", doc("A", body="first changed"))
    put(tmp_path, "c.md", doc("C", body="third"))
    (tmp_path / "b.md").unlink()
    r = rag.ingest(tmp_path)
    assert (r.updated, r.added, r.removed, r.skipped) == (["A@1"], ["C@1"], ["B@1"], [])


def test_no_old_chunk_survives_a_replace(tmp_path):
    put(tmp_path, "a.md", doc("A", body="the number is seven"))
    rag = fresh()
    rag.ingest(tmp_path)
    put(tmp_path, "a.md", doc("A", body="the number is nine"))
    rag.ingest(tmp_path)
    ev = rag.search("what is the number", AccessContext("staff"))
    assert isinstance(ev, Evidence) and "seven" not in ev.context and "nine" in ev.context
    assert rag.store.count() == 1


@pytest.mark.parametrize(
    "text,reason",
    [
        ("no front matter", "front matter"),
        (doc("A").replace("owner: o\n", ""), "missing field: owner"),
        (doc("A", level="nope"), "unknown access_level"),
        (doc("A", roles="[bad role!]"), "allowed_roles"),
        (doc("A", current="maybe"), "is_current"),
    ],
)
def test_bad_file_is_rejected_others_still_load(tmp_path, text, reason):
    put(tmp_path, "bad.md", text)
    put(tmp_path, "good.md", doc("G"))
    r = fresh().ingest(tmp_path)
    assert r.added == ["G@1"]
    assert len(r.rejected) == 1 and reason in r.rejected[0][1] and "bad.md" in r.rejected[0][0]


def test_same_doc_and_version_twice_is_rejected(tmp_path):
    put(tmp_path, "a.md", doc("A"))
    put(tmp_path, "b.md", doc("A", body="other"))
    r = fresh().ingest(tmp_path)
    assert r.added == ["A@1"] and "duplicate" in r.rejected[0][1]


def test_duplicate_chunk_kept_once_but_not_across_access_rules(tmp_path):
    put(tmp_path, "a.md", doc("A", body="same words"))
    put(tmp_path, "b.md", doc("B", body="same words"))  # same rules: duplicate
    put(tmp_path, "c.md", doc("C", body="same words", roles="[admin]"))  # other rules: kept
    rag = fresh()
    r = rag.ingest(tmp_path)
    assert r.duplicates == [("B@1::0", "A@1::0")]
    assert rag.store.count() == 2


@settings(max_examples=25, deadline=None)
@given(order=st.randoms(use_true_random=False), runs=st.integers(1, 3))
def test_ingest_is_order_free_and_repeatable(order, runs):
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        names = [f"f{i}.md" for i in range(5)]
        texts = [doc(f"D{i % 3}", version=str(i), body="shared body" if i % 2 else f"body {i}") for i in range(5)]
        pairs = list(zip(names, texts))
        order.shuffle(pairs)
        for n, t in pairs:
            put(folder, n, t)
        a, b = fresh(), fresh(SqliteStore(":memory:"))
        for _ in range(runs):
            a.ingest(folder)
            b.ingest(folder)
        reference = fresh()
        shutil.rmtree(folder)
        folder.mkdir()
        for n, t in sorted(pairs):
            put(folder, n, t)
        reference.ingest(folder)
        assert a.store.fingerprints() == b.store.fingerprints() == reference.store.fingerprints()
        assert a.store.count() == b.store.count() == reference.store.count()
