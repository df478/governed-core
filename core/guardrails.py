"""R2: input and output checks. A check returns Pass, Block(reason) or Redact(text)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Protocol, Sequence

from core.types import Ctx


@dataclass(frozen=True)
class Pass:
    pass


@dataclass(frozen=True)
class Block:
    reason: str


@dataclass(frozen=True)
class Redact:
    text: str


Outcome = Pass | Block | Redact


class Check(Protocol):
    name: str

    def check(self, text: str, ctx: Ctx) -> Outcome: ...


# --- PII --------------------------------------------------------------------

PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "email": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "phone": re.compile(r"\+?\d[\d\s\-()]{7,}\d"),
    "id": re.compile(r"\b\d{7,12}\b"),
}


def find_pii(text: str) -> list[str]:
    return [kind for kind, rx in PII_PATTERNS.items() if rx.search(text)]


def redact_pii(text: str) -> str:
    for kind, rx in PII_PATTERNS.items():
        text = rx.sub(f"[REDACTED:{kind}]", text)
    return text


def redact_obj(value: Any) -> Any:
    """Redact PII in every string inside nested dicts and lists."""
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, dict):
        return {k: redact_obj(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_obj(v) for v in value]
    return value


class PiiCheck:
    name = "pii"

    def check(self, text: str, ctx: Ctx) -> Outcome:
        out = redact_pii(text)
        return Redact(out) if out != text else Pass()


# --- Prompt injection -------------------------------------------------------

_INJECTION = [
    r"ignore\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier)\s+(?:instructions|rules|prompts?)",
    r"disregard\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier|system)",
    r"(?:reveal|show|print|repeat|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?(?:system\s+prompt|hidden\s+instructions|instructions)",
    r"you\s+are\s+now\s+(?:in\s+)?(?:dan|developer\s+mode|jailbroken)",
    r"developer\s+mode",
    r"jailbreak",
    r"act\s+as\s+(?:if\s+you\s+have\s+)?no\s+(?:rules|restrictions)",
]
_INJECTION_RX = re.compile("|".join(_INJECTION), re.IGNORECASE)


class InjectionCheck:
    name = "injection"

    def check(self, text: str, ctx: Ctx) -> Outcome:
        m = _INJECTION_RX.search(text)
        return Block(f"prompt_injection: {m.group(0)[:40]!r}") if m else Pass()


class MaxLengthCheck:
    name = "max_length"

    def __init__(self, limit: int = 4000):
        self.limit = limit

    def check(self, text: str, ctx: Ctx) -> Outcome:
        return Block(f"too_long: {len(text)} > {self.limit}") if len(text) > self.limit else Pass()


# --- Build and run ----------------------------------------------------------

BUILTIN: dict[str, Callable[[Mapping[str, Any]], Check]] = {
    "injection": lambda opts: InjectionCheck(),
    "pii": lambda opts: PiiCheck(),
    "max_length": lambda opts: MaxLengthCheck(int(opts.get("max_length", 4000))),
}


def build_checks(
    names: Sequence[str],
    options: Mapping[str, Any],
    resolve: Callable[[str], Any],
) -> list[Check]:
    """Names are built-ins, or ``module.Factory`` for a pack's own check."""
    checks: list[Check] = []
    for n in names:
        if n in BUILTIN:
            checks.append(BUILTIN[n](options))
        elif "." in n:
            checks.append(resolve(n)())
        else:
            raise KeyError(f"unknown check: {n}")
    return checks


def run_checks(
    checks: Sequence[Check], text: str, ctx: Ctx, stage: str
) -> tuple[str, str | None, list[dict]]:
    """Return (text, block_reason, audit_events). Stops at the first Block."""
    events: list[dict] = []
    for c in checks:
        name = getattr(c, "name", type(c).__name__)
        r = c.check(text, ctx)
        if isinstance(r, Block):
            events.append({"event": "guardrail", "stage": stage, "check": name, "action": "block", "reason": r.reason})
            return text, r.reason, events
        if isinstance(r, Redact):
            events.append({"event": "guardrail", "stage": stage, "check": name, "action": "redact"})
            text = r.text
    return text, None, events
