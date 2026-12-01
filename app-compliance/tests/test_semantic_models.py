"""Real local models on the compliance corpus. Slow (loads ~560 MB), so opt-in:

    $env:RUN_MODEL_TESTS = "1"; ..\\.venv\\Scripts\\python -m pytest -q tests/test_semantic_models.py
"""
import os

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("RUN_MODEL_TESTS") != "1", reason="set RUN_MODEL_TESTS=1")
pytest.importorskip("sentence_transformers")

from compliance_app import llm_choice  # noqa: E402
from core import Answer, Request  # noqa: E402


@pytest.fixture(scope="module")
def gov(tmp_path_factory):
    from core import Governed, load_pack
    from conftest import PACK_DIR

    os.environ["COMPLIANCE_SEMANTIC"] = "1"
    try:
        pack = load_pack(PACK_DIR)
        assert llm_choice.apply_semantic(pack)
    finally:
        os.environ.pop("COMPLIANCE_SEMANTIC", None)
    d = tmp_path_factory.mktemp("sem")
    os.environ.setdefault("COMPLIANCE_DATA_DIR", str(d / "data"))
    return Governed(pack, audit_path=d / "audit.jsonl", sleep=lambda s: None)


# Measured at min_similarity 0.65: word search abstains on both (Spanish, no shared words).
# English synonyms ("a present from a customer") stay below 0.65; multi-query covers those.
@pytest.mark.parametrize("q,doc", [
    ("¿Puedo aceptar un regalo de un cliente?", "POL-GIFT-003"),
    ("¿Cuánto tiempo guardamos los registros de clientes?", "REG-DATA-010"),
])
def test_meaning_search_finds_the_right_policy(gov, q, doc):
    r = gov.handle(Request("ana", "operations", q))
    ids = [s["doc_id"] for s in r.data.get("sources", [])] if isinstance(r, Answer) else []
    view = gov.pack.services["hitl"].store.get(r.ticket_id).view if getattr(r, "ticket_id", None) else {}
    ids += [s["doc_id"] for s in view.get("sources", [])]
    assert doc in ids


@pytest.mark.parametrize("q", ["What is the parking policy for visitors?", "¿Cuál es la receta del pastel de chocolate?"])
def test_meaning_search_still_abstains_when_nothing_matches(gov, q):
    r = gov.handle(Request("ana", "operations", q))
    assert isinstance(r, Answer) and r.data["status"] == "abstained"


def test_meaning_search_keeps_hidden_documents_hidden(gov):
    r = gov.handle(Request("bruno", "finance", "What are the AML transaction monitoring thresholds?"))
    assert "POL-AML-004" not in str(getattr(r, "data", {}))
