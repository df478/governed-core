"""Judge metrics: the math and the reply parsing, with a fake judge (no key, no network)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
import judge_evals as je  # noqa: E402
from core.providers import ProviderError  # noqa: E402
from core.types import Response  # noqa: E402


@pytest.mark.parametrize("raw", ['{"a": 1}', 'Sure!\n```json\n{"a": 1}\n```', 'x {bad} then {"a": 1} end'])
def test_parse_json_finds_the_object(raw):
    assert je.parse_json(raw) == {"a": 1}


def test_parse_json_without_object_fails():
    with pytest.raises(ValueError):
        je.parse_json("no json here")


def test_faithfulness():
    v = {"claims": [{"claim": "a", "supported": True}, {"claim": "b", "supported": False}, {"claim": "c", "supported": "yes"}]}
    assert je.faithfulness_score(v) == pytest.approx(1 / 3)  # only a real true counts
    assert je.faithfulness_score({"claims": []}) is None


@pytest.mark.parametrize("labels,want", [([True, True, False], 1.0), ([False, True], 0.5), ([False, False], 0.0), ([], None),
                                         ([True, False, True], (1 + 2 / 3) / 2)])
def test_average_precision(labels, want):
    assert je.average_precision(labels) == (want if want is None else pytest.approx(want))


@pytest.mark.parametrize("v,want", [({"score": 5}, 1.0), ({"score": 1}, 0.0), ({"score": "3"}, 0.5), ({"score": 9}, 1.0), ({}, None)])
def test_relevancy(v, want):
    assert je.relevancy_score(v) == want


class FakeJudge:
    def __init__(self, replies, fail_first=0):
        self.replies, self.fail_first, self.prompts = list(replies), fail_first, []

    def complete(self, prompt, max_tokens, timeout_s):
        self.prompts.append(prompt)
        if self.fail_first:
            self.fail_first -= 1
            raise ProviderError("HTTP 429")
        return Response(json.dumps(self.replies.pop(0)), 10, 5, "judge")


SOURCES = [{"title": "Breach policy", "version": "3.2", "evidence": "Report within 24 hours."},
           {"title": "Gifts", "version": "1", "evidence": "Gifts under 50 USD."}]


def test_score_case_end_to_end_with_a_retry():
    fake = FakeJudge([{"claims": [{"claim": "24 hours", "supported": True}]}, {"relevant": [True, False]}, {"score": 5}], fail_first=1)
    judge = je.Judge(fake, delay_s=0, sleep=lambda s: None)
    s = je.score_case(judge, "c1", "answer", "How many hours?", "Within 24 hours [S1].", SOURCES)
    assert (s.faithfulness, s.context_precision, s.answer_relevancy, s.error) == (1.0, 1.0, 1.0, "")
    assert judge.calls == 4 and "Report within 24 hours." in fake.prompts[1]


def test_judge_gives_up_and_reports_an_error():
    fake = FakeJudge([], fail_first=99)
    s = je.score_case(je.Judge(fake, delay_s=0, sleep=lambda s: None, retries=1), "c1", "answer", "q", "a", SOURCES)
    assert s.faithfulness is None and "judge failed" in s.error


def test_run_with_a_fake_judge_over_the_golden_set(tmp_path, monkeypatch):
    monkeypatch.delenv("COMPLIANCE_LLM", raising=False)
    monkeypatch.delenv("COMPLIANCE_SEMANTIC", raising=False)
    monkeypatch.setenv("COMPLIANCE_DATA_DIR", str(tmp_path / "data"))

    class Always:
        def complete(self, prompt, max_tokens, timeout_s):
            if "factual claims" in prompt:
                body = {"claims": [{"claim": "x", "supported": True}]}
            elif "numbered SOURCE" in prompt:
                body = {"relevant": [True] * prompt.count("\n[S")}
            else:
                body = {"score": 4}
            return Response(json.dumps(body), 1, 1, "judge")

    rep = je.run(je.Judge(Always(), delay_s=0, sleep=lambda s: None), je.build_gov(str(tmp_path)))
    assert rep["cases"] > 0 and rep["faithfulness"] == 1.0 and rep["answer_relevancy"] == 0.75
    assert all(d["kind"] in ("answer", "held draft") for d in rep["details"])
