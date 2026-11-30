import pytest
from hypothesis import given, strategies as st

from plugins.rag.chunking import chunk_spans, section_starts, split

line = st.one_of(
    st.text(alphabet="abc defg\t", max_size=60),
    st.text(alphabet="abc defg", min_size=1, max_size=30).map(lambda s: "# " + s),
    st.text(alphabet="abc defg", min_size=1, max_size=30).map(lambda s: "### " + s),
)
texts = st.lists(line, max_size=12).map("\n".join)
sizes = st.integers(5, 80).flatmap(lambda size: st.tuples(st.just(size), st.integers(0, size - 1)))


@given(texts, sizes)
def test_every_visible_character_is_covered(text, size_overlap):
    size, overlap = size_overlap
    covered = set()
    for s, e in chunk_spans(text, size, overlap):
        covered.update(range(s, e))
    assert all(i in covered for i, ch in enumerate(text) if not ch.isspace())


@given(texts, sizes)
def test_chunks_obey_size_and_never_cross_a_heading(text, size_overlap):
    size, overlap = size_overlap
    starts = [s for s in section_starts(text) if s > 0]
    for s, e in chunk_spans(text, size, overlap):
        assert e - s <= size
        assert not any(s < h < e for h in starts)


@given(texts, sizes)
def test_split_gives_no_empty_chunks(text, size_overlap):
    assert all(c.strip() for c in split(text, *size_overlap))


def test_heading_starts_a_new_chunk():
    parts = split("# A\nalpha\n# B\nbeta", 100, 10)
    assert parts == ["# A\nalpha", "# B\nbeta"]


def test_long_section_is_windowed_with_overlap():
    spans = chunk_spans("x" * 25, 10, 3)
    assert spans[0] == (0, 10) and spans[1][0] == 7 and spans[-1][1] == 25


@pytest.mark.parametrize("size,overlap", [(0, 0), (10, 10), (10, -1)])
def test_bad_sizes_raise(size, overlap):
    with pytest.raises(ValueError):
        chunk_spans("abc", size, overlap)
