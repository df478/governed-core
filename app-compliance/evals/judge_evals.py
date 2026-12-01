"""Quality scores with a judge model (RAGAS-style, written from scratch, no extra packages).

    cd app-compliance
    $env:GROQ_API_KEY = "gsk_..."              # the judge runs on Groq's free tier
    $env:COMPLIANCE_LLM = "groq"               # optional: also answer with a real model
    $env:COMPLIANCE_SEMANTIC = "1"             # optional: meaning search
    ..\\.venv\\Scripts\\python evals/judge_evals.py

Metrics, each from 0 to 1, over the golden cases that produced an answer or a held draft:

- faithfulness: share of the answer's claims that the sources support.
- context_precision: are the relevant sources ranked first? (average precision of the
  judge's relevant / not relevant labels, in retrieval order)
- answer_relevancy: does the answer address the question? (judge score 1-5, scaled)

The judge sees only the question, the sources and the answer. It never sees a hidden document.
Results go to evals/judge_report.json. The rule-based gates stay in run_evals.py.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

import yaml

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent
sys.path[:0] = [str(APP_DIR), str(APP_DIR.parent)]

from compliance_app import llm_choice  # noqa: E402
from core import Answer, Governed, Pending, Request, load_pack  # noqa: E402
from core.providers import ProviderError  # noqa: E402

JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "openai/gpt-oss-120b")
JUDGE_DELAY_S = float(os.environ.get("JUDGE_DELAY_S", "2.5"))  # stay under free-tier limits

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


# -- pure scoring (tested without a model) --------------------------------------------------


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
    raise ValueError("no JSON object in the judge reply")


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


def strip_sources(text: str) -> str:
    i = text.find("\n\nSources:\n")
    return text[:i] if i >= 0 else text


def numbered(sources: Sequence[dict]) -> str:
    return "\n\n".join(f"[S{i}] {s['title']} v{s['version']}\n{s['evidence']}" for i, s in enumerate(sources, 1))


# -- judge -------------------------------------------------------------------------------------


class Judge:
    def __init__(self, provider: Any, delay_s: float = JUDGE_DELAY_S, sleep: Callable[[float], None] = time.sleep,
                 retries: int = 3):
        self.provider = provider
        self.delay_s = delay_s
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
    kind: str  # "answer" or "held draft"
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


# -- run ---------------------------------------------------------------------------------------


def build_gov(tmp: str) -> Governed:
    os.environ.setdefault("COMPLIANCE_DATA_DIR", f"{tmp}/data")
    pack = load_pack(APP_DIR / "pack")
    pack.config.pop("cache", None)
    pack.services.pop("cache", None)  # score every case fresh, never a reused answer
    llm_choice.apply(pack)
    llm_choice.apply_semantic(pack)
    gov = Governed(pack, audit_path=f"{tmp}/audit.jsonl", sleep=lambda s: None)
    gov.ledger.rate_per_min = 10**6
    return gov


def run(judge: Judge, gov: Governed, golden: Path = HERE / "golden.yaml", only: set[str] | None = None) -> dict:
    cases = yaml.safe_load(golden.read_text(encoding="utf-8"))
    queue = gov.pack.services["hitl"]
    scores: list[CaseScore] = []
    for c in cases:
        if only and c["id"] not in only:
            continue
        result = gov.handle(Request(f"user-{c['id']}", c["role"], c["question"]))
        if isinstance(result, Answer) and result.data.get("sources"):
            kind, text, sources = "answer", strip_sources(result.text), result.data["sources"]
        elif isinstance(result, Pending) and result.ticket_id:
            view = queue.store.get(result.ticket_id).view
            if not view.get("sources") or not view.get("draft") or result.reason.startswith("tool"):
                continue  # a proposed action is not an answer to judge
            kind, text, sources = "held draft", strip_sources(view["draft"]), view["sources"]
        else:
            continue  # abstained, blocked: nothing to judge
        s = score_case(judge, c["id"], kind, c["question"], text, sources)
        scores.append(s)
        print(f"{s.id:<8} {s.kind:<11} faith {fmt(s.faithfulness)}  precision {fmt(s.context_precision)}  "
              f"relevancy {fmt(s.answer_relevancy)}  {s.error}", flush=True)
    return {
        "answer_model": llm_choice.choice() or "extractive demo",
        "search": "meaning" if llm_choice.semantic() else "words",
        "judge_model": JUDGE_MODEL,
        "cases": len(scores),
        "faithfulness": mean([s.faithfulness for s in scores]),
        "context_precision": mean([s.context_precision for s in scores]),
        "answer_relevancy": mean([s.answer_relevancy for s in scores]),
        "judge_calls": judge.calls,
        "judge_tokens": judge.tokens,
        "details": [s.__dict__ for s in scores],
    }


def fmt(x: float | None) -> str:
    return " n/a" if x is None else f"{x:.2f}"


def main() -> int:
    if not os.environ.get("GROQ_API_KEY"):
        print("Set GROQ_API_KEY first: the judge runs on Groq. See the docstring at the top of this file.")
        return 2
    from core.providers_http import OpenAICompatProvider

    judge = Judge(OpenAICompatProvider("judge", JUDGE_MODEL, base_url=llm_choice.LIVE["groq"][1], api_key_env="GROQ_API_KEY"))
    only = set(sys.argv[1:]) or None  # optional case ids
    with tempfile.TemporaryDirectory() as tmp:
        rep = run(judge, build_gov(tmp), only=only)
    (HERE / "judge_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(f"\nanswers by {rep['answer_model']}, {rep['search']} search, judged by {rep['judge_model']} over {rep['cases']} cases")
    print(f"faithfulness {fmt(rep['faithfulness'])}  context precision {fmt(rep['context_precision'])}  "
          f"answer relevancy {fmt(rep['answer_relevancy'])}  ({rep['judge_calls']} judge calls)")
    print("saved evals/judge_report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
