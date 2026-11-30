"""R4.2: reciprocal rank fusion. BM25 and cosine scores are not on one scale, so ranks are merged."""
from __future__ import annotations

from typing import Sequence


def rrf(rankings: Sequence[Sequence[str]], k: int = 60) -> list[tuple[str, float]]:
    """Each ranking is an ordered list of ids, best first. Returns (id, score), best first."""
    score: dict[str, float] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for pos, ident in enumerate(ranking, start=1):
            if ident in seen:
                continue
            seen.add(ident)
            score[ident] = score.get(ident, 0.0) + 1.0 / (k + pos)
    return sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))
