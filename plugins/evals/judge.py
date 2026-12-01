"""Judge scores for RAG answers (RAGAS-style, written from scratch, no extra packages).

Any app runs its golden cases, then calls ``score_case`` per answer with a ``Judge`` around
any provider (``core.providers_http.OpenAICompatProvider`` for Groq). Metrics, 0 to 1:

- faithfulness: share of the answer's claims that the sources support.
- context_precision: average precision of the judge's relevant / not relevant labels, in
  retrieval order (are the useful sources first?).
- answer_relevancy: does the answer address the question? (judge score 1-5, scaled)

The judge sees only the question, the sources the user was allowed to read, and the answer.
Sources are dicts with ``title``, ``version`` and ``evidence`` (``asdict(plugins.rag.Source)``).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from core.providers import ProviderError

FAITH_PROMPT = """You check an answer against its sources. Split the ANSWER into short factual claims.
For each claim, say if the SOURCES directly support it. Ignore source markers like [S1].
Reply with JSON only: {{"claims": [{{"claim": "...", "supported": true}}]}}

SOURCES:
{sources}

ANSWER:
{answer}"""

PRECISION_PROMPT = """For each numbered SOURCE, say if it is useful to answer the QUESTION.
Reply with JSON only: {{"relevant": [true, false, ...]}} with exactly {n} values, in order.

QUESTION: {question}

{sources}"""

RELEVANCY_PROMPT = """Rate how well the ANSWER addresses the QUESTION, from 1 (not at all) to 5 (fully and directly).
Do not judge whether it is true. Reply with JSON only: {{"score": 4, "why": "..."}}

QUESTION: {question}

ANSWER:
{answer}"""


def parse_json(raw: str) -> dict:
    """Models wrap JSON in prose or code fences. Take the first {...} block that parses."""
    raw = re.sub(r"```(?:json)?", "", raw or "")
    start = raw.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(raw)):
            depth += raw[i] == "{"
            depth -= raw[i] == "}"
            if depth == 0:
                try:
                    out = json.loads(raw[start : i + 1])
                    if isinstance(out, dict):
                        return out
                except ValueError:
                    pass
                break
        start = raw.find("{", start + 1)
    raise ValueError("no JSON object in the reply")


def faithfulness_score(verdict: dict) -> float | None:
    claims = [c for c in verdict.get("claims", []) if isinstance(c, dict)]
    if not claims:
        return None
    return sum(1 for c in claims if c.get("supported") is True) / len(claims)


def average_precision(labels: Sequence[bool]) -> float | None:
    """Mean of precision@k at each relevant position. 1.0 when every relevant source comes first."""
    hits, total = 0, 0.0
    for k, rel in enumerate(labels, 1):
        if rel:
            hits += 1
            total += hits / k
    return total / hits if hits else (0.0 if labels else None)


def relevancy_score(verdict: dict) -> float | None:
    try:
        s = float(verdict["score"])
    except (KeyError, TypeError, ValueError):
        return None
    return max(0.0, min(1.0, (s - 1) / 4))


def numbered(sources: Sequence[dict]) -> str:
    return "\n\n".join(f"[S{i}] {s['title']} v{s['version']}\n{s['evidence']}" for i, s in enumerate(sources, 1))


class Judge:
    def __init__(self, provider: Any, delay_s: float = 2.5, sleep: Callable[[float], None] = time.sleep, retries: int = 3):
        self.provider = provider
        self.delay_s = delay_s  # free tiers limit requests per minute
        self.sleep = sleep
        self.retries = retries
        self.calls = 0
        self.tokens = 0

    def ask(self, prompt: str) -> dict:
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            if self.calls:
                self.sleep(self.delay_s)
            self.calls += 1
            try:
                r = self.provider.complete(prompt, max_tokens=1200, timeout_s=60)
                self.tokens += r.tokens_in + r.tokens_out
                return parse_json(r.text)
            except (ProviderError, ValueError) as e:
                last = e
                self.sleep(self.delay_s * (2 ** attempt))  # 429 or a bad reply: wait, try again
        raise RuntimeError(f"judge failed: {last}")


@dataclass
class CaseScore:
    id: str
    kind: str  # for example "answer" or "held draft"
    faithfulness: float | None = None
    context_precision: float | None = None
    answer_relevancy: float | None = None
    unsupported: list[str] = field(default_factory=list)
    error: str = ""


def score_case(judge: Judge, cid: str, kind: str, question: str, answer: str, sources: list[dict]) -> CaseScore:
    out = CaseScore(cid, kind)
    try:
        f = judge.ask(FAITH_PROMPT.format(sources=numbered(sources), answer=answer))
        out.faithfulness = faithfulness_score(f)
        out.unsupported = [c.get("claim", "") for c in f.get("claims", []) if isinstance(c, dict) and c.get("supported") is not True]
        p = judge.ask(PRECISION_PROMPT.format(question=question, sources=numbered(sources), n=len(sources)))
        labels = [bool(x) for x in p.get("relevant", [])][: len(sources)]
        out.context_precision = average_precision(labels)
        out.answer_relevancy = relevancy_score(judge.ask(RELEVANCY_PROMPT.format(question=question, answer=answer)))
    except RuntimeError as e:
        out.error = str(e)
    return out


def mean(xs: Sequence[float | None]) -> float | None:
    vals = [x for x in xs if x is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


def summary(scores: Sequence[CaseScore]) -> dict[str, float | None]:
    return {
        "cases": len(scores),
        "faithfulness": mean([s.faithfulness for s in scores]),
        "context_precision": mean([s.context_precision for s in scores]),
        "answer_relevancy": mean([s.answer_relevancy for s in scores]),
    }


def fmt(x: float | None) -> str:
    return " n/a" if x is None else f"{x:.2f}"
