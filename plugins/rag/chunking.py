"""R1.3: split by heading first, then by size with overlap. A chunk never crosses a heading."""
from __future__ import annotations

import re

_HEADING = re.compile(r"^#{1,6}[ \t]+\S", re.MULTILINE)


def section_starts(text: str) -> list[int]:
    return sorted({0} | {m.start() for m in _HEADING.finditer(text)})


def chunk_spans(text: str, chunk_chars: int = 800, overlap: int = 80) -> list[tuple[int, int]]:
    if chunk_chars < 1 or overlap < 0 or overlap >= chunk_chars:
        raise ValueError("need chunk_chars >= 1 and 0 <= overlap < chunk_chars")
    bounds = section_starts(text) + [len(text)]
    step = chunk_chars - overlap
    spans: list[tuple[int, int]] = []
    for s, e in zip(bounds, bounds[1:]):
        if not text[s:e].strip():
            continue
        if e - s <= chunk_chars:
            spans.append((s, e))
            continue
        i = s
        while True:
            j = min(i + chunk_chars, e)
            spans.append((i, j))
            if j >= e:
                break
            i += step
    return spans


def split(text: str, chunk_chars: int = 800, overlap: int = 80) -> list[str]:
    parts = (text[s:e].strip() for s, e in chunk_spans(text, chunk_chars, overlap))
    return [p for p in parts if p]
