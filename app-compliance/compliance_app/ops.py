"""Numbers for the ops view. They come from the audit log only (R10.4)."""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable


def _p95(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[max(0, -(-95 * len(ordered) // 100) - 1)]  # nearest rank


def summarize(records: Iterable[dict], monthly_cap_usd: float, tickets: dict[str, int] | None = None) -> dict[str, Any]:
    recs = list(records)
    reqs = [r for r in recs if "event" not in r]
    events = [r for r in recs if "event" in r]
    decisions = Counter(r.get("decision", "?") for r in reqs)
    durations = [r["duration_ms"] for r in reqs if isinstance(r.get("duration_ms"), int)]
    cost = sum(float(r.get("cost") or 0) for r in reqs)
    tickets = tickets or {}
    return {
        "records": len(recs),
        "requests": len(reqs),
        "resumed": sum(1 for r in reqs if r.get("resumes")),
        "decisions": dict(decisions),
        "answered": decisions["answered"],
        "escalated": decisions["pending"],
        "abstained": decisions["abstained"],
        "blocked": decisions["blocked"] + decisions["rejected"],
        "unavailable": decisions["unavailable"],
        "budget_refused": decisions["budget_exhausted"],
        "tokens_in": sum(int(r.get("tokens_in") or 0) for r in reqs),
        "tokens_out": sum(int(r.get("tokens_out") or 0) for r in reqs),
        "cost_usd": round(cost, 6),
        "cost_share_of_cap": round(cost / monthly_cap_usd, 6) if monthly_cap_usd else 0.0,
        "monthly_cap_usd": monthly_cap_usd,
        "latency_ms": {"avg": round(sum(durations) / len(durations)) if durations else 0, "p95": _p95(durations)},
        "by_risk": dict(Counter(r.get("risk", "?") for r in reqs)),
        "by_model": dict(Counter(r["model"] for r in reqs if r.get("model"))),
        "escalations_to_backup": sum(1 for e in events if e["event"] == "escalated"),
        "tickets": tickets,
        "overdue": tickets.get("overdue", 0),
    }
