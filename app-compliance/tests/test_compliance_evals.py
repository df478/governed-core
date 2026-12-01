"""The golden set must meet the brief's thresholds, and the checks must really be able to fail."""
import sys
from pathlib import Path

import pytest
import yaml

EVALS = Path(__file__).resolve().parent.parent / "evals"
sys.path.insert(0, str(EVALS))
import run_evals  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import cost_estimate  # noqa: E402


def test_golden_set_is_big_enough_and_covers_every_outcome():
    cases = yaml.safe_load((EVALS / "golden.yaml").read_text(encoding="utf-8"))
    assert len(cases) >= 15 and len({c["id"] for c in cases}) == len(cases)
    assert {c["status"] for c in cases} == {"answered", "abstained", "waiting_review", "blocked"}


def test_thresholds_are_met():
    rep = run_evals.run()
    assert rep.passed, rep.failures
    m = rep.metrics
    assert m["leaks"] == 0 and m["high_risk_held"] == 1.0 and m["abstain_correct"] == 1.0
    assert m["citation_coverage"] >= 0.95 and m["audit_chain_ok"]


def test_a_broken_access_check_is_caught_as_a_leak(monkeypatch):
    from plugins.rag.access import AccessPolicy

    monkeypatch.setattr(AccessPolicy, "readable", lambda self, chunk, role: True)
    rep = run_evals.run()
    assert not rep.passed and rep.metrics["leaks"] > 0


def test_answers_without_sources_are_caught(monkeypatch):
    from plugins.rag.extractive import ExtractiveProvider
    from core.types import Response

    def no_markers(self, prompt, max_tokens, timeout_s):
        return Response("Staff may do anything they like without asking.", 10, 10, self.name)

    monkeypatch.setattr(ExtractiveProvider, "complete", no_markers)
    rep = run_evals.run()
    assert not rep.passed


def test_skipping_review_for_high_risk_is_caught(monkeypatch):
    import importlib.util

    from core.workflow import END

    # Run the golden set against a pack whose decide step never holds anything.
    spec_path = Path(run_evals.APP_DIR / "pack" / "steps.py")
    src = spec_path.read_text(encoding="utf-8").replace('if reason:\n        return _hold(state, ctx, reason, final, payload)', "if False:\n        pass")
    assert src != spec_path.read_text(encoding="utf-8")
    import shutil
    import tempfile

    tmp = Path(tempfile.mkdtemp()) / "pack"
    shutil.copytree(run_evals.APP_DIR / "pack", tmp)
    (tmp / "steps.py").write_text(src, encoding="utf-8")
    rep = run_evals.run(pack_dir=tmp)
    assert not rep.passed and rep.metrics["high_risk_held"] < 1.0


# -- cost -----------------------------------------------------------------------

@pytest.mark.parametrize("users,expected", [(500, 508.47), (750, 762.70), (1000, 1016.94)])
def test_cost_matches_the_adr(users, expected):
    assert cost_estimate.estimate(users)["total"] == pytest.approx(expected, abs=0.01)


def test_cost_parts_match_the_adr_lines():
    parts = cost_estimate.estimate(500)["parts_at_500"]
    assert parts == {"claude-haiku": 293.04, "claude-sonnet": 97.68, "embeddings": 0.41}
    assert cost_estimate.estimate(1000)["share_of_budget"] < 0.51
