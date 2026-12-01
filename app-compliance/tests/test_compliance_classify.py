import pytest
from hypothesis import given, strategies as st

from compliance_app.classify import RISK_ORDER, classify


@pytest.mark.parametrize(
    "text,triggers,risk",
    [
        ("How many hours do I have to report a suspected breach?", (), "low"),
        ("What is the gift limit?", ("financial",), "medium"),
        ("Can I skip the training? I need an exception.", ("exception_request",), "medium"),
        ("Do we have to report this to the regulator?", ("regulatory",), "high"),
        ("Create an exception request for the delay", ("exception_request", "action_request"), "high"),
        ("Abre un caso por la multa del cliente", ("regulatory", "action_request"), "high"),
        ("¿Cuál es el límite de transferencia?", ("financial",), "medium"),
        ("Necesito una excepción para omitir el paso", ("exception_request",), "medium"),
        ("How long do we keep customer records?", (), "low"),
    ],
)
def test_examples(text, triggers, risk):
    c = classify(text)
    assert set(c.triggers) == set(triggers) and c.risk == risk


@given(st.text(max_size=200))
def test_never_fails_and_risk_matches_triggers(text):
    c = classify(text)
    assert c.risk in RISK_ORDER
    if "regulatory" in c.triggers or "action_request" in c.triggers:
        assert c.risk == "high"
    elif c.triggers:
        assert c.risk == "medium"
    else:
        assert c.risk == "low"
