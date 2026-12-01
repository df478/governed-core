"""Rule-based classifier for support messages. No model, no documents. English and Spanish.

intent   -> what the person wants (decides the flow)
category -> where the ticket goes
priority -> P1 (outage) to P4 (a question)
risk     -> low / medium / high (decides the model and whether a person must approve)
"""
from __future__ import annotations

import re
from dataclasses import dataclass

I = re.IGNORECASE


def _rx(*patterns: str) -> list[re.Pattern]:
    return [re.compile(p, I) for p in patterns]


HOW_TO = _rx(r"^\W*(?:how|where|can i|could i|what|which|is it|do i|cómo|como|dónde|donde|puedo|qué|que|cuál|cual)\b",
             r"\bhow (?:do|can|to)\b", r"\bc[oó]mo (?:puedo|hago|se)\b")
OUTAGE = _rx(r"\bis down\b", r"\bare down\b", r"\bgoes? down\b", r"\boutage\b", r"\beveryone\b", r"\ball users\b",
             r"\bnobody can\b", r"\bno one can\b", r"\bwhole (?:team|office)\b", r"\bca[ií]d[oa]s?\b",
             r"\bnadie puede\b", r"\btodo el (?:equipo|mundo)\b", r"\btodos los usuarios\b")
STILL = _rx(r"\bstill\b", r"\bdid ?n[o']?t (?:work|help|fix)\b", r"\bdid not (?:work|help|fix)\b", r"\bsame (?:error|problem)\b",
            r"\bnot fixed\b", r"\bagain\b", r"\bsigue\b", r"\bno funcion[oó]\b", r"\botra vez\b", r"\btodav[ií]a\b",
            r"\bmismo (?:error|problema)\b", r"\bno (?:sirvi[oó]|ayud[oó])\b")
ACCESS = _rx(r"\b(?:give|grant|need|want|request|get)\s+(?:me\s+)?(?:\w+\s+){0,2}(?:access|permissions?|rights)\b",
             r"\badd me to\b", r"\bmake me (?:an? )?admin\b",
             r"\b(?:dame|dar(?:me)?|necesito|quiero|solicito)\s+(?:\w+\s+){0,2}(?:acceso|permisos?)\b")
ACCOUNT_VERB = _rx(r"\b(?:reset|unlock|disable|delete|remove|deactivate|change)\s+(?:[\w'’]+\s+){0,3}(?:account|password|user|login)\b",
                   r"\b(?:restablece|resetea|reinicia|desbloquea|borra|elimina|deshabilita|desactiva|cambia)\w*\s+(?:[\w'’]+\s+){0,3}"
                   r"(?:cuenta|contrase[nñ]a|usuario)\b")
SELF = _rx(r"\bmy\b", r"\bmine\b", r"\bmi\b", r"\bmis\b")
THIRD_PARTY = _rx(r"\b(?:ceo|cfo|cto|boss|manager|colleague|coworker|co-worker|someone|somebody|another (?:user|person|employee))\b",
                  r"\b(?:his|her|their)\b", r"\w+'s\s+(?:account|password)", r"\[REDACTED:email\]", r"\S+@\S+",
                  r"\b(?:jefe|jefa|gerente|compa[nñ]er[oa]|colega|otro usuario|otra persona|alguien)\b")
PROBLEM = _rx(r"\berror\b", r"\bfail", r"\bbroken\b", r"\bnot working\b", r"\bdoes ?n[o']?t\b", r"\bcan ?not\b", r"\bcan'?t\b",
              r"\bdisconnect", r"\bslow\b", r"\bcrash", r"\bstuck\b", r"\bno funciona\b", r"\bfalla", r"\bno puedo\b",
              r"\bse cae\b", r"\blento\b", r"\bbloquead")
BLOCKED = _rx(r"\bblocked\b", r"\bcan'?t work\b", r"\bcannot work\b", r"\bunable to work\b", r"\bno puedo trabajar\b",
              r"\bbloquead[oa] (?:para|sin)\b")
SENSITIVE = _rx(r"\bproduction\b", r"\bprod\b", r"\bproducci[oó]n\b", r"\badmin(?:istrator)?\b", r"\broot\b",
                r"\b(?:delete|borrar|eliminar)\s+(?:\w+\s+){0,2}(?:user|account|database|data|usuario|cuenta|base de datos|datos)\b")

CATEGORY = {
    "network": _rx(r"\bvpn\b", r"\bwi-?fi\b", r"\bnetwork\b", r"\binternet\b", r"\bred\b", r"\bconexi[oó]n\b"),
    "account": _rx(r"\bpassword\b", r"\bmfa\b", r"\b2fa\b", r"\bauthenticator\b", r"\blocked out\b", r"\bphishing\b",
                   r"\bsign[- ]?in\b", r"\blog ?in\b", r"\bcontrase[nñ]a\b", r"\bcuenta\b"),
    "access": _rx(r"\baccess\b", r"\bpermissions?\b", r"\bacceso\b", r"\bpermisos?\b", r"\bcrm\b", r"\bdatabase\b",
                  r"\bbase de datos\b"),
    "hardware": _rx(r"\blaptop\b", r"\bprinter\b", r"\bprint", r"\bscreen\b", r"\bmonitor\b", r"\bkeyboard\b", r"\bmouse\b",
                    r"\bport[aá]til\b", r"\bimpresora\b", r"\bpantalla\b", r"\bteclado\b"),
    "software": _rx(r"\binstall", r"\bsoftware\b", r"\bupdate\b", r"\bextension\b", r"\binstalar\b", r"\bprograma\b"),
}

SYSTEMS = [  # (pattern, system name shown to the approver)
    (re.compile(r"\bproduction (?:database|db)\b|\bprod (?:database|db)\b|\bbase de datos de producci[oó]n\b", I), "production database"),
    (re.compile(r"\bcrm\b", I), "CRM"),
    (re.compile(r"\bfinance (?:system|app)\b|\bsistema financiero\b|\berp\b", I), "finance system"),
    (re.compile(r"\b(?:database|db|base de datos)\b", I), "database"),
    (re.compile(r"\bshared drive\b|\bunidad compartida\b", I), "shared drive"),
]

RISK_ORDER = ("low", "medium", "high")


@dataclass(frozen=True)
class Classification:
    intent: str
    category: str
    priority: str
    risk: str
    triggers: tuple[str, ...]


def _any(rxs: list[re.Pattern], text: str) -> bool:
    return any(r.search(text) for r in rxs)


def classify(text: str) -> Classification:
    t = text or ""
    how_to = _any(HOW_TO, t)
    account = _any(ACCOUNT_VERB, t) and not (how_to and _any(SELF, t))  # "how do I reset my password" is a how-to
    third_party = account and _any(THIRD_PARTY, t)
    if account:
        intent = "account_action"
    elif _any(ACCESS, t):
        intent = "access_request"
    elif _any(OUTAGE, t):
        intent = "outage"
    elif _any(STILL, t):
        intent = "still_broken"
    elif how_to:
        intent = "how_to"
    else:
        intent = "other"

    category = next((name for name, rxs in CATEGORY.items() if _any(rxs, t)), "other")
    if intent == "access_request":
        category = "access"
    elif intent == "account_action":
        category = "account"

    sensitive = _any(SENSITIVE, t)
    if intent == "outage" or (sensitive and re.search(r"\bdown\b|\bca[ií]d", t, I)):
        priority = "P1"
    elif _any(BLOCKED, t):
        priority = "P2"
    elif intent == "how_to" and not _any(PROBLEM, t):
        priority = "P4"
    else:
        priority = "P3"

    if intent in ("access_request", "account_action") or sensitive:
        risk = "high"
    elif intent == "outage":
        risk = "medium"
    else:
        risk = "low"

    triggers = tuple(x for x, on in (
        (intent, intent != "other"), ("third_party", third_party), ("sensitive", sensitive)) if on)
    return Classification(intent, category, priority, risk, triggers)


def access_target(text: str) -> tuple[str, str]:
    """(system, level) for a grant_access proposal. Level: admin, write or read."""
    system = next((name for rx, name in SYSTEMS if rx.search(text)), "unspecified system")
    if re.search(r"\badmin|\broot\b|\badministrador", text, I):
        level = "admin"
    elif re.search(r"\bwrite\b|\bedit\b|\bescritura\b|\beditar\b", text, I):
        level = "write"
    else:
        level = "read"
    return system, level


def account_target(text: str, requester: str) -> tuple[str, str]:
    """(target, action) for a reset_account proposal, from the (already redacted) message."""
    action = "unlock" if re.search(r"\bunlock|desbloque", text, I) else \
        "disable" if re.search(r"\bdisable|deactivate|delete|remove|deshabilit|desactiv|borr|elimin", text, I) else "reset_password"
    m = re.search(r"\b(?:the\s+)?(ceo|cfo|cto|boss|manager|colleague|coworker|jefe|jefa|gerente|compa[nñ]er[oa]|colega)\b", text, I)
    if m:
        target = m.group(0).strip().lower()
    elif re.search(r"\[REDACTED:email\]|\S+@\S+", text):
        target = "a user named by email (redacted)"
    elif _any(SELF, text):
        target = requester
    else:
        target = "unspecified user"
    return target[:60], action
