"""Small BM25. Statistics come only from the texts given, which the store has already filtered."""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Sequence

_TOKEN = re.compile(r"\w+")

# Small English + Spanish list. Without it, words like "per" or "de" match every document.
STOPWORDS = frozenset(
    """a an the of to in on at for from by with and or but not is are was were be do does did i my me we our you your
    it its this that these those how what which who when where why can may must per as if then than so
    long many much often have has had will would should could any about
    el la los las un una unos unas de del al en y o pero no es son fue ser con por para que como cual quien cuando
    donde mi mis su sus se lo le les""".split()
)


def _stem(tok: str) -> str:
    """Plural strip only ('requests' -> 'request'). Not a real stemmer."""
    return tok[:-1] if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss") else tok


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS]


def scores(query: str, docs: Sequence[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    if not docs:
        return []
    tokens = [tokenize(d) for d in docs]
    n = len(docs)
    avg = (sum(len(t) for t in tokens) / n) or 1.0
    terms = set(tokenize(query))
    df = {t: sum(1 for d in tokens if t in d) for t in terms}
    out: list[float] = []
    for d in tokens:
        tf = Counter(d)
        s = 0.0
        for t in terms:
            if not df[t] or t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            f = tf[t]
            s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * len(d) / avg))
        out.append(s)
    return out
