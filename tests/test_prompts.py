import pytest
from hypothesis import given, strategies as st

from core.prompts import PromptError, parse_prompt

TEXT = "---\nversion: 1\nowner: o\nmodels: [m]\nvariables: [a]\n---\nHi {a}!\n"


def test_render_ok():
    p = parse_prompt("x.v1", TEXT)
    assert p.render({"a": "there"}) == "Hi there!\n"
    assert p.version == "1"


def test_value_is_not_expanded_twice():
    p = parse_prompt("x.v1", TEXT)
    assert p.render({"a": "{a}"}) == "Hi {a}!\n"


def test_missing_header_key():
    with pytest.raises(PromptError):
        parse_prompt("x", "---\nversion: 1\n---\nbody")


def test_undeclared_placeholder_in_body():
    with pytest.raises(PromptError):
        parse_prompt("x", "---\nversion: 1\nowner: o\nmodels: []\nvariables: []\n---\n{oops}")


@given(st.text(min_size=1, max_size=12).filter(lambda s: s != "a"))
def test_unknown_variable_always_raises(name):
    p = parse_prompt("x.v1", TEXT)
    with pytest.raises(PromptError):
        p.render({"a": "1", name: "2"})
