"""Shared types. No domain words here."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Union

RISKS = ("low", "medium", "high")

META_MAX_KEYS = 8
META_MAX_VALUE = 64
_META_KEY = re.compile(r"[a-z_]{1,32}")


@dataclass(frozen=True)
class Request:
    user: str
    role: str
    text: str
    risk: str = "low"  # low | medium | high
    critical: bool = False
    # Short labels the app attaches (for example a thread id). Steps read them; guardrails do not,
    # so they must never carry user text. Checked by ``meta_problem`` before anything runs.
    meta: Mapping[str, str] = field(default_factory=dict)


def meta_problem(meta: Any) -> str | None:
    """Why ``meta`` is not allowed, or None. Labels only: small keys, short string values."""
    if not isinstance(meta, Mapping):
        return "meta must be a mapping"
    if len(meta) > META_MAX_KEYS:
        return f"meta has more than {META_MAX_KEYS} keys"
    for k, v in meta.items():
        if not isinstance(k, str) or not _META_KEY.fullmatch(k):
            return f"meta key {k!r} must match [a-z_]{{1,32}}"
        if not isinstance(v, str) or len(v) > META_MAX_VALUE:
            return f"meta value for {k!r} must be a string of at most {META_MAX_VALUE} characters"
    return None


@dataclass(frozen=True)
class Response:
    text: str
    tokens_in: int
    tokens_out: int
    model: str


@dataclass(frozen=True)
class Ctx:
    """Read-only facts about the request in flight. Passed to checks and steps."""

    request: Request
    request_id: str
    pack_name: str


# --- Results: every expected failure is a value, not an exception -----------


@dataclass(frozen=True)
class Answer:
    text: str
    model: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    request_id: str = ""
    data: dict[str, Any] = field(default_factory=dict)  # from state.data["result"]: what a page may show


@dataclass(frozen=True)
class Blocked:
    reason: str
    request_id: str = ""


@dataclass(frozen=True)
class Pending:
    reason: str
    request_id: str = ""
    state: dict[str, Any] = field(default_factory=dict)
    ticket_id: str | None = None  # set when a review queue holds this request
    snapshot: dict[str, Any] = field(default_factory=dict, repr=False)  # private: only resume reads it


@dataclass(frozen=True)
class Unavailable:
    reason: str
    request_id: str = ""


@dataclass(frozen=True)
class BudgetExhausted:
    reason: str
    request_id: str = ""


Result = Union[Answer, Blocked, Pending, Unavailable, BudgetExhausted]


@dataclass(frozen=True)
class Decision:
    """A human decision on a held request. ``action``: approve | correct | reject."""

    action: str
    approver: str
    ticket_id: str
    at: float
    text: str | None = None
    reason: str | None = None


_RESULT_TYPES = {c.__name__: c for c in (Answer, Blocked, Pending, Unavailable, BudgetExhausted)}


def result_to_dict(result: "Result") -> dict[str, Any]:
    """JSON-safe form of a result. The private snapshot of a Pending is left out."""
    d = {f: getattr(result, f) for f in result.__dataclass_fields__ if f != "snapshot"}
    return {"type": type(result).__name__, **d}


def result_from_dict(d: dict[str, Any]) -> "Result":
    d = dict(d)
    return _RESULT_TYPES[d.pop("type")](**d)
