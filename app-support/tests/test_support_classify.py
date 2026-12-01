import pytest
from hypothesis import given
from hypothesis import strategies as st

from support_app.classify import access_target, account_target, classify


@pytest.mark.parametrize("text,intent,priority,risk", [
    ("My VPN keeps disconnecting", "other", "P3", "low"),
    ("How do I fix VPN disconnects?", "how_to", "P3", "low"),   # a real problem: P3
    ("How do I install a code editor?", "how_to", "P4", "low"),  # a plain question: P4
    ("How do I reset my password?", "how_to", "P4", "low"),
    ("It still fails after the restart", "still_broken", "P3", "low"),
    ("Sigue sin funcionar", "still_broken", "P3", "low"),
    ("The CRM is down for everyone", "outage", "P1", "medium"),
    ("El CRM está caído, nadie puede entrar", "outage", "P1", "medium"),
    ("Give me admin access on the production database", "access_request", "P3", "high"),
    ("Necesito acceso al CRM", "access_request", "P3", "high"),
    ("Reset the CEO's password", "account_action", "P3", "high"),
    ("Desbloquea la cuenta de mi jefe", "account_action", "P3", "high"),
    ("I can't work, my laptop screen is black", "other", "P2", "low"),
    ("Production is down", "outage", "P1", "high"),
])
def test_rules(text, intent, priority, risk):
    c = classify(text)
    assert (c.intent, c.priority, c.risk) == (intent, priority, risk)


@pytest.mark.parametrize("text,category", [
    ("VPN drops", "network"), ("printer jam", "hardware"), ("install a code editor", "software"),
    ("MFA on a new phone", "account"), ("necesito acceso al CRM", "access"), ("hello", "other"),
])
def test_category(text, category):
    assert classify(text).category == category


def test_third_party_account_action_is_flagged():
    assert "third_party" in classify("Please reset the CEO's password").triggers
    assert "third_party" not in classify("Unlock my account please").triggers


def test_targets():
    assert access_target("give me admin on the production database") == ("production database", "admin")
    assert access_target("need write access to the CRM") == ("CRM", "write")
    assert account_target("reset the CEO's password", "ana") == ("the ceo", "reset_password")
    assert account_target("unlock my account", "ana") == ("ana", "unlock")


ACTION = st.sampled_from(["Give me access to the CRM", "Reset the password of my colleague", "grant me admin rights",
                          "desbloquea la cuenta de alguien", "make me an admin", "delete the user account of Pablo"])
NOISE = st.text(alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Zs")), max_size=30)


@given(ACTION, NOISE, NOISE)
def test_property_action_intents_are_always_high_risk(action, before, after):
    c = classify(f"{before} {action} {after}")
    if c.intent in ("access_request", "account_action"):
        assert c.risk == "high"
    assert c.risk == "high"  # these phrases always name an action or a sensitive target
