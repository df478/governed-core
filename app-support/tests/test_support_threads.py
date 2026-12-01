import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from support_app.threads import MAX_TURNS, NotFound, ThreadStore


def test_owner_check_is_the_same_as_missing():
    s = ThreadStore()
    t = s.create("ana")
    with pytest.raises(NotFound):
        s.get(t.id, "pablo")
    with pytest.raises(NotFound):
        s.get("nope", "ana")


def test_keeps_the_last_turns_only():
    s = ThreadStore()
    t = s.create("ana")
    for i in range(MAX_TURNS + 3):
        s.add(t.id, "ana", "user", f"message {i}")
    h = s.history(t.id, "ana")
    assert len(h) == MAX_TURNS and h[-1].text == f"message {MAX_TURNS + 2}"


def test_turns_are_redacted():
    s = ThreadStore()
    t = s.create("ana")
    s.add(t.id, "ana", "user", "call me at +591 7123 4567 or ana@example.com")
    text = s.history(t.id, "ana")[0].text
    assert "7123" not in text and "ana@example.com" not in text and "[REDACTED:email]" in text


def test_steps_tried_and_drafts():
    s = ThreadStore()
    t = s.create("ana")
    s.add(t.id, "ana", "assistant", "1. restart", kind="steps", data={"steps": ["Restart the VPN client"]})
    assert s.steps_tried(t.id, "ana") == ["Restart the VPN client"]
    d = s.save_draft(t.id, "ana", {"title": "VPN fails"})
    assert s.take_draft(t.id, "ana", d) == {"title": "VPN fails"}
    with pytest.raises(NotFound):
        s.take_draft(t.id, "ana", d)  # once only


ops = st.lists(st.tuples(st.sampled_from(["ana", "pablo", "sofia"]), st.text(max_size=20)), max_size=25)


@settings(max_examples=60)
@given(ops)
def test_property_no_turn_of_one_user_reaches_another(writes):
    s = ThreadStore()
    threads = {u: s.create(u) for u in ("ana", "pablo", "sofia")}
    for user, text in writes:
        s.add(threads[user].id, user, "user", f"{user}:{text}")
    for user, t in threads.items():
        for other in threads:
            if other != user:
                with pytest.raises(NotFound):
                    s.history(t.id, other)
        assert all(x.text.startswith(f"{user}:") for x in s.history(t.id, user))
