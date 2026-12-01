from hypothesis import given, strategies as st

from plugins.rag import AccessContext, Evidence, NoEvidence, verify_citations
from plugins.rag.evidence import assess, build_context, find_conflict
from plugins.rag.types import Hit, Source
from rag_helpers import make_chunk, rag_with, words


def hit(i, text, score=0.03, **kw):
    return Hit(make_chunk(i, text, ["staff"], **kw), score)


def test_weak_when_scores_too_low():
    assert assess([hit(1, "a b c", score=0.01)], 1, 0.02, 1000) == NoEvidence("weak")


def test_no_hits_reason():
    assert assess([], 1, 0.02, 1000) == NoEvidence("no_access_or_no_match")


def test_min_hits_is_enforced():
    assert assess([hit(1, "x y z")], 2, 0.02, 1000) == NoEvidence("weak")


def test_conflict_flagged_for_same_topic_different_text():
    a = hit(1, "20 days of leave", tags={"topic": "leave"})
    b = hit(2, "10 days of leave", tags={"topic": "leave"})
    c = find_conflict([a, b])
    assert c and c.topic == "leave" and {s.doc_id for s in c.sources} == {"D1", "D2"}


def test_no_conflict_for_other_topic_or_same_text():
    assert find_conflict([hit(1, "x", tags={"topic": "a"}), hit(2, "y", tags={"topic": "b"})]) is None
    assert find_conflict([hit(1, "same", tags={"topic": "a"}), hit(2, "Same ", tags={"topic": "a"})]) is None


def test_conflict_reaches_the_caller():
    rag = rag_with(
        [
            make_chunk(1, "staff get 20 days annual leave", ["staff"], tags={"topic": "leave"}),
            make_chunk(2, "probation staff get 10 days annual leave", ["staff"], tags={"topic": "leave"}),
        ],
        min_score=0,
    )
    ev = rag.search("annual leave days", AccessContext("staff"))
    assert isinstance(ev, Evidence) and ev.conflict and ev.conflict.topic == "leave"


@given(st.lists(words, min_size=1, max_size=6), st.integers(40, 300))
def test_context_markers_match_sources_and_fit(texts, limit):
    hits = [hit(i, t) for i, t in enumerate(texts)]
    context, sources = build_context(hits, limit)
    assert len(context) <= limit + len(sources)  # one separator newline per extra source
    markers = [f"[S{i}]" for i in range(1, len(sources) + 1)]
    assert all(m in context for m in markers)
    assert f"[S{len(sources) + 1}]" not in context


def src(n):
    return [Source(f"D{i}", f"T{i}", "1", f"D{i}@1::0", "txt") for i in range(1, n + 1)]


def test_invented_marker_is_found():
    r = verify_citations("Staff get 20 days [S1]. Bonus is large [S7].", src(2))
    assert r.unknown_markers == ("[S7]",) and not r.ok


def test_uncited_claim_and_unused_source():
    r = verify_citations("Staff get twenty days of leave every year.", src(2))
    assert r.uncited_sentences and r.uncited_sources == ("D1@1::0", "D2@1::0")


def test_marker_after_the_period_counts_for_that_sentence():
    """Real models write "...breach. [S1]". Found with Groq: every such answer was held as uncited."""
    r = verify_citations("You have 24 hours to report a suspected breach. [S1]\nThen tell the officer in writing.[S1] [S2]", src(2))
    assert r.ok and r.uncited_sources == ()
    nbsp = verify_citations("Records are kept for 7\u202fyears after closing.\u202f[S1]", src(1))  # what Groq wrote
    assert nbsp.ok
    bad = verify_citations("You have 24 hours to report it. [S1] The officer then decides on any further steps.", src(1))
    assert bad.uncited_sentences == ("The officer then decides on any further steps.",)


def test_clean_answer_passes():
    r = verify_citations("Staff get twenty days of leave [S1].", src(1))
    assert r.ok and r.uncited_sources == ()


@given(st.lists(st.integers(1, 30), max_size=6), st.integers(0, 5))
def test_every_invented_marker_is_reported(nums, n_sources):
    answer = " ".join(f"[S{n}]" for n in nums)
    r = verify_citations(answer, src(n_sources))
    expected = {f"[S{n}]" for n in nums if n > n_sources}
    assert set(r.unknown_markers) == expected
