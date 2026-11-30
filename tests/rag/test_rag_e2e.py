from pathlib import Path

import pytest
import yaml

from core import Answer, Governed, PackError, Pending, Request, load_pack

PACK = Path(__file__).parent.parent.parent / "packs" / "rag_example"


@pytest.fixture
def gov(tmp_path):
    return Governed(load_pack(PACK), audit_path=tmp_path / "a.jsonl", sleep=lambda s: None)


def ask(gov, text, role="staff"):
    return gov.handle(Request(user="ana", role=role, text=text))


def test_allowed_question_cites_current_version(gov):
    r = ask(gov, "How far ahead must I send a leave request to my manager?")
    assert isinstance(r, Answer)
    assert "Leave policy v2 (HR-001)" in r.text and "v1" not in r.text.split("Sources:")[1]
    rec = gov.audit.read()[0]
    assert rec["documents"][0]["doc_id"] == "HR-001" and rec["access"]["role"] == "staff"
    assert rec["retrieval"][0]["result"] == "evidence"
    assert gov.audit.verify().ok


def test_denied_document_is_never_used_and_looks_like_no_evidence(gov):
    r = ask(gov, "What are the Band C salaries in USD per year?", role="staff")
    assert isinstance(r, Answer) and "could not find evidence" in r.text
    rec = gov.audit.read()[0]
    assert rec["documents"] == [] and "HR-900" not in str(rec)
    assert rec["model"] is None  # no model call without evidence


def test_the_same_question_works_for_admin(gov):
    r = ask(gov, "What are the Band C salaries in USD per year?", role="admin")
    assert isinstance(r, Answer) and "Salary bands" in r.text


def test_unrelated_question_abstains_and_is_audited(gov):
    r = ask(gov, "zebra quantum lasagna")
    assert isinstance(r, Answer) and "could not find evidence" in r.text
    assert gov.audit.read()[0]["retrieval"][0]["result"] == "no_evidence"


def test_conflicting_sources_go_to_a_human(gov):
    r = ask(gov, "How many days of paid annual leave per calendar year?")
    assert isinstance(r, Pending) and r.reason == "conflict:annual-leave"
    rec = gov.audit.read()[0]
    assert rec["decision"] == "pending" and rec["retrieval"][0]["conflict"] is True


def test_bad_rag_config_fails_at_startup(tmp_path):
    import shutil

    dst = tmp_path / "p"
    shutil.copytree(PACK, dst)
    cfg = yaml.safe_load((dst / "config.yaml").read_text())
    cfg["rag"]["overlap"] = 9999
    (dst / "config.yaml").write_text(yaml.safe_dump(cfg))
    with pytest.raises(PackError, match="rag: .*overlap"):
        load_pack(dst)


def test_missing_docs_folder_fails_at_startup(tmp_path):
    import shutil

    dst = tmp_path / "p"
    shutil.copytree(PACK, dst)
    cfg = yaml.safe_load((dst / "config.yaml").read_text())
    cfg["rag"]["docs"] = "nope/"
    (dst / "config.yaml").write_text(yaml.safe_dump(cfg))
    with pytest.raises(PackError, match="docs folder not found"):
        load_pack(dst)
