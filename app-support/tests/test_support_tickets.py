import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from support_app.tickets import TicketDraft, TicketStore, draft_with_model, model_draft, rule_draft


def rules(priority="P3", steps=()):
    return rule_draft("VPN keeps failing", "", "network", priority, list(steps))


def test_rule_draft_fields():
    d = rule_draft("It still fails", "My VPN keeps disconnecting", "network", "P3", ["Restart the VPN client"])
    assert d.category == "network" and d.affected_system == "VPN" and d.steps_tried == ["Restart the VPN client"]
    assert "My VPN keeps disconnecting" in d.summary


def test_draft_is_redacted():
    d = rule_draft("call me at +591 7123 4567, ana@example.com, VPN down", "", "network", "P3", [])
    assert "7123" not in d.summary + d.title and "ana@example.com" not in d.summary


GOOD = {"title": "VPN disconnects every hour", "category": "network", "priority": "P3",
        "summary": "VPN drops every hour since Monday.", "steps_tried": ["restart"], "affected_system": "VPN"}


def test_model_json_inside_prose_is_accepted():
    d = model_draft("Here it is:\n```json\n" + json.dumps(GOOD) + "\n```", rules())
    assert d.title == "VPN disconnects every hour"


@pytest.mark.parametrize("bad", ["not json", json.dumps({**GOOD, "priority": "urgent"}), json.dumps({**GOOD, "title": "x"}),
                                 json.dumps({**GOOD, "category": "coffee"})])
def test_invalid_model_json_is_rejected(bad):
    with pytest.raises(ValueError):
        model_draft(bad, rules())


def test_outage_is_never_downgraded_by_the_model():
    d = model_draft(json.dumps({**GOOD, "priority": "P3"}), rules("P1"))
    assert d.priority == "P1"


def test_steps_tried_come_from_the_thread_not_the_model():
    given_steps = ["Sign in with your company account", "Switch the protocol to TCP"]
    d = model_draft(json.dumps({**GOOD, "steps_tried": ["Reinstall VPN client"]}), rules(steps=given_steps))
    assert d.steps_tried == given_steps


def test_unknown_system_from_the_model_is_filled_by_the_rules():
    d = model_draft(json.dumps({**GOOD, "affected_system": "unknown"}), rules())
    assert d.affected_system == "VPN"


def test_retry_once_then_rules():
    replies = iter(["nope", json.dumps(GOOD)])
    d, src = draft_with_model(lambda: next(replies), rules())
    assert src == "model" and d.title == GOOD["title"]
    d2, src2 = draft_with_model(lambda: "still not json", rules())
    assert src2 == "rules" and d2 == rules()


text = st.text(max_size=400)


@settings(max_examples=150)
@given(text, text, st.sampled_from(["network", "access", "hardware", "software", "account", "other", "weird"]),
       st.sampled_from(["P1", "P2", "P3", "P4", "P9"]), st.lists(st.text(max_size=300), max_size=12))
def test_property_rule_draft_is_always_valid(msg, prev, cat, pri, steps):
    d = rule_draft(msg, prev, cat, pri, steps)
    TicketDraft.model_validate(d.model_dump())  # re-validates every field


def test_store_mine_and_queue(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPPORT_DATA_DIR", str(tmp_path))
    clock = iter([1.0, 2.0, 3.0])
    TicketStore.add(rules("P3").model_dump(), "ana", "employee", "t1", clock=lambda: next(clock))
    TicketStore.add(rules("P1").model_dump(), "pablo", "employee", "t2", clock=lambda: next(clock))
    TicketStore.add(rules("P2").model_dump(), "ana", "employee", "t3", clock=lambda: next(clock))
    assert [t["priority"] for t in TicketStore.mine("ana")] == ["P2", "P3"]  # newest first
    assert [t["priority"] for t in TicketStore.queue()] == ["P1", "P2", "P3"]
    with pytest.raises(Exception):
        TicketStore.add({"title": "x"}, "ana", "employee", "t4")  # never stores an invalid ticket
