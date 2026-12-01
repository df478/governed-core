"""A provider that needs no model: it answers by quoting the best sentences of the sources in the prompt.

Prompt shape it reads (what ``Evidence.context`` produces):

    [S1] Title (v2)
    text of source one

    [S2] Other title (v1)
    text of source two

    Question: ...

Every sentence it writes ends with the marker of the source it came from, so a citation
check passes by construction. It is honest about being an excerpt tool, not a language model.
"""
from __future__ import annotations

import re

from core.types import Response
from plugins.rag.bm25 import tokenize

_SOURCE = re.compile(r"^\[S(\d+)\][^\n]*\n", re.MULTILINE)
_QUESTION = re.compile(r"^Question:[ \t]*(.*)$", re.MULTILINE)
_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def parse_sources(prompt: str) -> dict[int, str]:
    """Marker number -> source text, for the markers present in the prompt."""
    marks = list(_SOURCE.finditer(prompt))
    out: dict[int, str] = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(prompt)
        body = prompt[m.end() : end]
        q = _QUESTION.search(body)
        out[int(m.group(1))] = (body[: q.start()] if q else body).strip()
    return out


def _sentences(text: str) -> list[str]:
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]  # skip headings
    return [s.strip() for s in _SPLIT.split("\n".join(lines)) if len(s.split()) >= 3]


class ExtractiveProvider:
    def __init__(self, name: str, max_sentences: int = 3):
        self.name = name
        self.max_sentences = max_sentences

    def complete(self, prompt: str, max_tokens: int, timeout_s: float) -> Response:
        sources = parse_sources(prompt)
        q = _QUESTION.findall(prompt)
        question = set(tokenize(q[-1])) if q else set()
        ranked: list[tuple[float, int, int, str]] = []
        for n, text in sources.items():
            for pos, s in enumerate(_sentences(text)):
                overlap = len(question & set(tokenize(s)))
                ranked.append((overlap, -n, -pos, s))
        ranked.sort(reverse=True)
        chosen = [r for r in ranked if r[0] > 0][: self.max_sentences] or ranked[:1]
        chosen.sort(key=lambda r: (-r[1], -r[2]))  # back to source order, then sentence order
        lines: list[str] = []
        used = 0
        for _, neg_n, _, s in chosen:
            line = f"- {s.rstrip('.!?:;, ')} [S{-neg_n}]."
            if lines and used + len(line) > max(1, max_tokens) * 4:
                break
            lines.append(line)
            used += len(line)
        text = "\n".join(lines) if lines else "No sources were provided."
        return Response(text=text, tokens_in=max(1, len(prompt) // 4), tokens_out=max(1, len(text) // 4), model=self.name)
