"""Rule-based risk classifier. No model, no documents. Words in English and Spanish."""
from __future__ import annotations

import re
from dataclasses import dataclass

RISK_ORDER = ("low", "medium", "high")

PATTERNS: dict[str, list[str]] = {
    "regulatory": [
        r"\bregulat", r"\bsanction", r"\bfines?\b", r"\bpenalt", r"\baml\b", r"money laundering",
        r"\bauthorit", r"\bsuspicious\b", r"\bmulta", r"\bsanci[oó]n", r"\blavado\b", r"\bregulador",
        r"\bautoridad", r"\bsospechos",
    ],
    "financial": [
        r"\bamount", r"\blimit", r"\btransfer", r"\bfees?\b", r"\bpayment", r"\busd\b", r"\$\s?\d",
        r"\bl[ií]mite", r"\bmonto", r"\bcomisi[oó]n", r"\btransferencia", r"\bpago",
    ],
    "exception_request": [
        r"\bexception", r"\bwaive", r"\boverride", r"\bskip\b", r"\bbypass", r"\bexcepci[oó]n",
        r"\bomitir", r"\bsaltar",
    ],
    "action_request": [
        r"^\W*(?:please\s+)?(?:open|create|submit|release|approve|raise|file)\b",
        r"\b(?:open|create|submit|raise|file)\s+(?:an?\s+|the\s+)?(?:exception|request|ticket|case)\b",
        r"^\W*(?:por favor\s+)?(?:abre|abrir|crea|crear|aprueba|aprobar|libera|liberar|env[ií]a|enviar)\b",
    ],
}
_COMPILED = {k: [re.compile(p, re.IGNORECASE) for p in v] for k, v in PATTERNS.items()}


@dataclass(frozen=True)
class Classification:
    triggers: tuple[str, ...]
    risk: str


def classify(text: str) -> Classification:
    found = tuple(name for name, rxs in _COMPILED.items() if any(rx.search(text) for rx in rxs))
    if "regulatory" in found or "action_request" in found:
        risk = "high"
    elif "financial" in found or "exception_request" in found:
        risk = "medium"
    else:
        risk = "low"
    return Classification(found, risk)
