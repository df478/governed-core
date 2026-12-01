"""R5 + R6: is the evidence enough, do sources disagree, what may the answer cite.

Nothing here calls an LLM. It reports. A step, or a human, decides.
"""
from __future__ import annotations

import re
from typing import Sequence

from plugins.rag.types import CitationReport, Conflict, Evidence, Hit, NoEvidence, Source

_MARKER = re.compile(r"\[S(\d+)\]")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
MIN_CLAIM_WORDS = 4  # a sentence shorter than this is not treated as a claim


def to_source(hit: Hit, text: str | None = None) -> Source:
    c = hit.chunk
    return Source(c.doc_id, c.title, c.version, c.chunk_id, text if text is not None else c.text)


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def find_conflict(hits: Sequence[Hit]) -> Conflict | None:
    """Two hits with the same `topic` tag, from different documents or versions, with different text."""
    by_topic: dict[str, list[Hit]] = {}
    for h in hits:
        topic = h.chunk.tags.get("topic")
        if topic:
            by_topic.setdefault(topic, []).append(h)
    for topic in sorted(by_topic):
        group = by_topic[topic]
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                if a.chunk.doc_key != b.chunk.doc_key and _norm(a.chunk.text) != _norm(b.chunk.text):
                    return Conflict(topic, (to_source(a), to_source(b)))
    return None


def assess(
    hits: Sequence[Hit], min_hits: int, min_score: float, max_context_chars: int, min_similarity: float | None = None
) -> Evidence | NoEvidence:
    if not hits:
        return NoEvidence("no_access_or_no_match")
    # A hit found only by the vector search has a fused score of about 1/(rrf_k+1), under the
    # usual min_score. With a meaning model, a high cosine is strong evidence on its own.
    strong = [
        h for h in hits
        if h.score >= min_score or (min_similarity is not None and (h.similarity or 0.0) >= min_similarity)
    ]
    if len(strong) < max(1, min_hits):
        return NoEvidence("weak")
    context, sources = build_context(strong, max_context_chars)
    return Evidence(context, tuple(sources), tuple(strong), find_conflict(strong))


def build_context(hits: Sequence[Hit], max_chars: int) -> tuple[str, list[Source]]:
    parts: list[str] = []
    sources: list[Source] = []
    used = 0
    for h in hits:
        n = len(sources) + 1
        head = f"[S{n}] {h.chunk.title} (v{h.chunk.version})\n"
        room = max_chars - used - len(head) - 1
        if room <= 0:
            break
        text = h.chunk.text
        if len(text) > room:
            if sources:  # keep whole sources only, except the first one may be cut
                break
            text = text[:room]
        parts.append(head + text + "\n")
        sources.append(to_source(h, text))
        used += len(head) + len(text) + 1
    return "\n".join(parts), sources


# "...breach. [S1]" : the marker belongs to the sentence before it. Move it inside the period
# before splitting, or the real sentence looks uncited (real models write it this way).
_TRAILING_MARKERS = re.compile(r"([.!?])((?:[^\S\n]*\[S\d+\])+)")  # any space but a new line (models emit U+202F)


def verify_citations(answer: str, sources: Sequence[Source]) -> CitationReport:
    answer = _TRAILING_MARKERS.sub(lambda m: m.group(2) + m.group(1), answer)
    found = _MARKER.findall(answer)
    valid = {str(i) for i in range(1, len(sources) + 1)}
    unknown = tuple(dict.fromkeys(f"[S{n}]" for n in found if n not in valid))
    cited = {n for n in found if n in valid}
    uncited_sources = tuple(s.chunk_id for i, s in enumerate(sources, start=1) if str(i) not in cited)
    sentences = [s.strip() for s in _SENTENCE_SPLIT.split(answer) if s.strip()]
    uncited = tuple(s for s in sentences if len(s.split()) >= MIN_CLAIM_WORDS and not _MARKER.search(s))
    return CitationReport(unknown, uncited_sources, uncited)
