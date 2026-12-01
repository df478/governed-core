"""Judge scores for the compliance app. The scoring itself is shared: plugins/evals/judge.py.

    cd app-compliance
    $env:GROQ_API_KEY = "gsk_..."              # the judge runs on Groq's free tier
    $env:COMPLIANCE_LLM = "groq"               # optional: also answer with a real model
    $env:COMPLIANCE_SEMANTIC = "1"             # optional: meaning search
    ..\\.venv\\Scripts\\python evals/judge_evals.py [case ids]

Scores the golden cases that produced an answer or a held draft (never a proposed action).
Results go to evals/judge_report.json. The rule-based gates stay in run_evals.py.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent
sys.path[:0] = [str(APP_DIR), str(APP_DIR.parent)]

from compliance_app import llm_choice  # noqa: E402
from core import Answer, Governed, Pending, Request, load_pack  # noqa: E402
from plugins.evals.judge import (  # noqa: E402,F401  (re-exported for the tests and older imports)
    CaseScore,
    Judge,
    average_precision,
    faithfulness_score,
    fmt,
    mean,
    numbered,
    parse_json,
    relevancy_score,
    score_case,
    summary,
)

JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "openai/gpt-oss-120b")
JUDGE_DELAY_S = float(os.environ.get("JUDGE_DELAY_S", "2.5"))


def strip_sources(text: str) -> str:
    """This app appends a "Sources:" block to every answer. The judge reads the body only."""
    i = text.find("\n\nSources:\n")
    return text[:i] if i >= 0 else text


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
        **summary(scores),
        "judge_calls": judge.calls,
        "judge_tokens": judge.tokens,
        "details": [s.__dict__ for s in scores],
    }


def main() -> int:
    if not os.environ.get("GROQ_API_KEY"):
        print("Set GROQ_API_KEY first: the judge runs on Groq. See the docstring at the top of this file.")
        return 2
    from core.providers_http import OpenAICompatProvider

    judge = Judge(OpenAICompatProvider("judge", JUDGE_MODEL, base_url=llm_choice.LIVE["groq"][1], api_key_env="GROQ_API_KEY"),
                  delay_s=JUDGE_DELAY_S)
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
