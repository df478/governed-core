import pytest
from hypothesis import given, strategies as st

from core.budget import Ledger

PRICES = {"cheap": {"in": 1.0, "out": 5.0}, "big": {"in": 3.0, "out": 15.0}}


def ledger(monthly=10.0, per_user=5.0, rate=100, clock=lambda: 0.0):
    return Ledger(PRICES, monthly, per_user, rate, 0.8, clock)


def test_cost_matches_adr_example():
    # ADR: 79,200 Haiku calls of 1200 in / 500 out -> USD 293.04
    c = ledger().cost("cheap", 79_200 * 1200, 79_200 * 500)
    assert c == pytest.approx(293.04)


def test_modes():
    lg = ledger(monthly=10)
    assert lg.mode() == "normal"
    lg.total = 8
    assert lg.mode() == "saver"
    lg.total = 10
    assert lg.mode() == "exhausted"


def test_exhausted_only_critical():
    lg = ledger(monthly=10)
    lg.total = 10
    assert not lg.check("u").allowed
    assert lg.check("u", critical=True).allowed


def test_user_quota():
    lg = ledger(per_user=1)
    lg.by_user["u"] = 1
    v = lg.check("u", critical=True)
    assert not v.allowed and v.reason == "user_quota"


def test_rate_limit_window():
    now = [0.0]
    lg = ledger(rate=2, clock=lambda: now[0])
    assert lg.check("u").allowed and lg.check("u").allowed
    assert lg.check("u").reason == "rate_limit"
    now[0] = 61
    assert lg.check("u").allowed


def test_cheapest():
    assert ledger().cheapest() == "cheap"


calls = st.lists(
    st.tuples(st.sampled_from(["u1", "u2"]), st.sampled_from(list(PRICES)), st.integers(-5, 10**6), st.integers(-5, 10**6)),
    max_size=30,
)


@given(calls)
def test_spend_never_decreases_and_sums(cs):
    lg = ledger()
    prev, expected = 0.0, 0.0
    for user, model, tin, tout in cs:
        c = lg.add(user, model, tin, tout)
        assert c >= 0 and lg.total >= prev
        prev = lg.total
        expected += c
    assert lg.total == pytest.approx(expected)
    assert sum(lg.by_user.values()) == pytest.approx(lg.total)


@given(st.floats(0, 100), st.booleans())
def test_past_cap_only_critical_passes(over, critical):
    lg = ledger(monthly=10, per_user=10**9)
    lg.total = 10 + over
    assert lg.check("u", critical=critical).allowed == critical
