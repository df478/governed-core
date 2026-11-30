"""Shared types. No domain words here."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Union

RISKS = ("low", "medium", "high")


@dataclass(frozen=True)
class Request:
    user: str
    role: str
    text: str
    risk: str = "low"  # low | medium | high
    critical: bool = False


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


@dataclass(frozen=True)
class Blocked:
    reason: str
    request_id: str = ""


@dataclass(frozen=True)
class Pending:
    reason: str
    request_id: str = ""
    state: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Unavailable:
    reason: str
    request_id: str = ""


@dataclass(frozen=True)
class BudgetExhausted:
    reason: str
    request_id: str = ""


Result = Union[Answer, Blocked, Pending, Unavailable, BudgetExhausted]
