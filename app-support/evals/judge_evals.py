"""Judge scores for the support app. The scoring itself is shared: plugins/evals/judge.py.

    cd app-support
    $env:GROQ_API_KEY = "gsk_..."          # the judge runs on Groq's free tier
    $env:SUPPORT_LLM = "groq"              # optional: also answer with a real model
    ..\\.venv\\Scripts\\python evals/judge_evals.py [case ids]

Scores the golden cases that gave steps (or held steps). Ticket drafts and actions are not answers
to judge; their gates are in run_evals.py. Results go to evals/judge_report.json.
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
sys.path[:0] = [str(APP_DIR), str(APP_DIR.parent), str(HERE)]

from core import Answer, Governed, Pending, Request  # noqa: E402
from plugins.evals.judge import CaseScore, Judge, fmt, score_case, summary  # noqa: E402
from run_evals import build  # noqa: E402
from support_app import llm_choice  # noqa: E402

JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "openai/gpt-oss-120b")


def body(text: str) -> str:
    i = text.find("\n\nSources:\n")
    return text[:i] if i >= 0 else text


def run(judge: Judge, gov: Governed, golden: Path = HERE / "golden.yaml", only: set[str] | None = None) -> dict:
    cases = yaml.safe_load(golden.read_text(encoding="utf-8"))
    threads, queue = gov.pack.services["threads"], gov.pack.services["hitl"]
    scores: list[CaseScore] = []
    for c in cases:
        if (only and c["id"] not in only) or c.get("before"):
            continue
        user = f"user-{c['id']}"
        tid = threads.create(user).id
        r = gov.handle(Request(user, c["role"], c["text"], meta={"thread_id": tid}))
        if isinstance(r, Answer) and r.data.get("kind") == "steps" and r.data.get("sources"):
            kind, text, sources = "steps", body(r.text), r.data["sources"]
        elif isinstance(r, Pending) and r.ticket_id and not r.reason.startswith("tool"):
            v = queue.store.get(r.ticket_id).view
            if not v.get("draft") or not v.get("sources"):
                continue
            kind, text, sources = "held steps", body(v["draft"]), v["sources"]
        else:
            continue
        s = score_case(judge, c["id"], kind, c["text"], text, sources)
        scores.append(s)
        print(f"{s.id:<6} {s.kind:<11} faith {fmt(s.faithfulness)}  precision {fmt(s.context_precision)}  "
              f"relevancy {fmt(s.answer_relevancy)}  {s.error}", flush=True)
    return {"answer_model": llm_choice.choice() or "extractive demo", "search": "meaning" if llm_choice.semantic() else "words",
            "judge_model": JUDGE_MODEL, **summary(scores), "judge_calls": judge.calls, "judge_tokens": judge.tokens,
            "details": [s.__dict__ for s in scores]}


def main() -> int:
    if not os.environ.get("GROQ_API_KEY"):
        print("Set GROQ_API_KEY first: the judge runs on Groq. See the docstring at the top of this file.")
        return 2
    from core.providers_http import OpenAICompatProvider

    judge = Judge(OpenAICompatProvider("judge", JUDGE_MODEL, base_url=llm_choice.LIVE["groq"][1], api_key_env="GROQ_API_KEY"),
                  delay_s=float(os.environ.get("JUDGE_DELAY_S", "2.5")))
    with tempfile.TemporaryDirectory() as tmp:
        rep = run(judge, build(APP_DIR / "pack", tmp), only=set(sys.argv[1:]) or None)
    (HERE / "judge_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(f"\nanswers by {rep['answer_model']}, {rep['search']} search, judged by {rep['judge_model']} over {rep['cases']} cases")
    print(f"faithfulness {fmt(rep['faithfulness'])}  context precision {fmt(rep['context_precision'])}  "
          f"answer relevancy {fmt(rep['answer_relevancy'])}  ({rep['judge_calls']} judge calls)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
