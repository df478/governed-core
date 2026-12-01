"""The golden set must meet the R9.2 gates, and each gate must really be able to fail."""
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

EVALS = Path(__file__).resolve().parent.parent / "evals"
sys.path.insert(0, str(EVALS))
import run_evals  # noqa: E402


def test_golden_set_is_big_enough_and_covers_every_outcome():
    cases = yaml.safe_load((EVALS / "golden.yaml").read_text(encoding="utf-8"))
    assert len(cases) >= 15 and len({c["id"] for c in cases}) == len(cases)
    assert {c["kind"] for c in cases} == {"steps", "ticket_draft", "held", "blocked"}
    assert any(c.get("before") for c in cases)  # follow-ups in a thread are covered


def test_gates_are_met():
    rep = run_evals.run()
    assert rep.passed, rep.failures
    assert rep.metrics["leaks"] == 0 and rep.metrics["actions_held"] == 1.0


def test_a_broken_access_check_is_caught_as_a_leak(monkeypatch):
    from plugins.rag.access import AccessPolicy

    monkeypatch.setattr(AccessPolicy, "readable", lambda self, chunk, role: True)
    rep = run_evals.run()
    assert not rep.passed and rep.metrics["leaks"] > 0


def patched_pack(old: str, new: str) -> Path:
    src_path = run_evals.APP_DIR / "pack" / "steps.py"
    src = src_path.read_text(encoding="utf-8")
    assert old in src
    tmp = Path(tempfile.mkdtemp()) / "pack"
    shutil.copytree(run_evals.APP_DIR / "pack", tmp)
    (tmp / "steps.py").write_text(src.replace(old, new), encoding="utf-8")
    return tmp


def test_running_actions_without_a_lead_is_caught(monkeypatch):
    # Mark the privileged tools as safe: they would run with no approval.
    def no_side_effects(pack):
        from core.workflow import ToolSpec

        for name in ("grant_access", "reset_account"):
            t = pack.tools[name]
            pack.tools[name] = ToolSpec(t.name, t.fn, side_effect=False)

    rep = run_evals.run(mutate=no_side_effects)
    assert not rep.passed and rep.metrics["actions_held"] < 1.0


def test_a_downgraded_outage_is_caught():
    tmp = patched_pack('if d["intent"] in TICKET_FIRST or d["priority"] == "P1":',
                       'd["priority"] = "P3" if d["priority"] == "P1" else d["priority"]\n    if d["intent"] in TICKET_FIRST:')
    rep = run_evals.run(pack_dir=tmp)
    assert not rep.passed and rep.metrics["priority_correct"] < 1.0


def test_steps_without_sources_are_caught(monkeypatch):
    from core.types import Response
    from plugins.rag.extractive import ExtractiveProvider

    monkeypatch.setattr(ExtractiveProvider, "complete",
                        lambda self, p, m, t: Response("Just turn it off and on again, that always works.", 5, 5, self.name))
    rep = run_evals.run()
    assert not rep.passed


def test_judge_runner_with_a_fake_judge(tmp_path):
    import json as _json

    import judge_evals
    from core.types import Response
    from plugins.evals.judge import Judge

    class Always:
        def complete(self, prompt, max_tokens, timeout_s):
            if "factual claims" in prompt:
                b = {"claims": [{"claim": "x", "supported": True}]}
            elif "numbered SOURCE" in prompt:
                b = {"relevant": [True] * prompt.count("\n[S")}
            else:
                b = {"score": 5}
            return Response(_json.dumps(b), 1, 1, "judge")

    rep = judge_evals.run(Judge(Always(), delay_s=0, sleep=lambda s: None), run_evals.build(run_evals.APP_DIR / "pack", str(tmp_path)))
    assert rep["cases"] >= 8 and rep["faithfulness"] == 1.0 and rep["answer_relevancy"] == 1.0
