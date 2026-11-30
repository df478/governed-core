from hypothesis import given, strategies as st

from core.providers import FakeProvider
from core.router import Router
from core.types import Response, Unavailable

NAMES = ["a", "b", "c", "d"]
nosleep = lambda s: None


def make(fails, approved, routing_model, fallback, retries=1):
    provs = {n: FakeProvider(n, always_fail=fails.get(n, False)) for n in NAMES}
    return Router(
        provs,
        approved=approved,
        routing={"low": routing_model, "medium": routing_model, "high": routing_model},
        fallback=fallback,
        retries=retries,
        sleep=nosleep,
    )


def test_picks_model_by_risk():
    provs = {"s": FakeProvider("s"), "l": FakeProvider("l")}
    r = Router(provs, ["s", "l"], {"low": "s", "high": "l"}, sleep=nosleep)
    assert r.complete("hi", risk="high").model == "l"
    assert r.complete("hi", risk="low").model == "s"
    assert r.complete("hi", risk="weird").model == "l"  # unknown risk -> riskiest


def test_retries_then_succeeds():
    p = FakeProvider("s", fail_times=2)
    r = Router({"s": p}, ["s"], {"high": "s"}, retries=2, sleep=nosleep)
    assert isinstance(r.complete("hi", risk="high"), Response)
    assert p.calls == 3


def test_fallback_on_timeout():
    provs = {"s": FakeProvider("s", timeout=True), "f": FakeProvider("f")}
    r = Router(provs, ["s", "f"], {"high": "s"}, fallback=["f"], retries=0, sleep=nosleep)
    assert r.complete("hi", risk="high").model == "f"


def test_trace_records_attempts():
    p = FakeProvider("s", fail_times=1)
    r = Router({"s": p}, ["s"], {"high": "s"}, retries=1, sleep=nosleep)
    trace = []
    r.complete("hi", risk="high", trace=trace)
    assert [t["event"] for t in trace] == ["model_error", "model_ok"]


@given(
    approved=st.lists(st.sampled_from(NAMES), unique=True),
    primary=st.sampled_from(NAMES),
    fallback=st.lists(st.sampled_from(NAMES), unique=True),
    saver=st.one_of(st.none(), st.sampled_from(NAMES)),
)
def test_model_always_approved(approved, primary, fallback, saver):
    r = make({}, approved, primary, fallback)
    res = r.complete("q", risk="low", saver_model=saver)
    if isinstance(res, Response):
        assert res.model in approved
    else:
        assert isinstance(res, Unavailable)


@given(
    approved=st.lists(st.sampled_from(NAMES), unique=True, min_size=1),
    primary=st.sampled_from(NAMES),
    fallback=st.lists(st.sampled_from(NAMES), unique=True),
)
def test_all_fail_gives_unavailable(approved, primary, fallback):
    r = make({n: True for n in NAMES}, approved, primary, fallback)
    assert isinstance(r.complete("q", risk="low"), Unavailable)
