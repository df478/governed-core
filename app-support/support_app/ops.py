"""Numbers for the ops view. They come from the audit log (and the ticket file for ticket counts)."""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable


def _p95(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[max(0, -(-95 * len(ordered) // 100) - 1)]  # nearest rank


def summarize(records: Iterable[dict], monthly_cap_usd: float, approvals: dict[str, int] | None = None,
              tickets: list[dict] | None = None) -> dict[str, Any]:
    recs = list(records)
    reqs = [r for r in recs if "event" not in r]
    events = [r for r in recs if "event" in r]
    decisions = Counter(r.get("decision", "?") for r in reqs)
    durations = [r["duration_ms"] for r in reqs if isinstance(r.get("duration_ms"), int)]
    cost = sum(float(r.get("cost") or 0) for r in reqs)
    approvals = approvals or {}
    tickets = tickets or []
    drafts = [r["ticket_draft"] for r in reqs if isinstance(r.get("ticket_draft"), dict)]
    return {
        "requests": len(reqs),
        "answered": decisions["answered"],
        "held_for_lead": decisions["pending"],
        "no_evidence": decisions["abstained"],
        "blocked": decisions["blocked"] + decisions["rejected"],
        "tickets_opened": decisions["ticket_opened"],
        "ticket_drafts": len(drafts),
        "drafts_by_model": sum(1 for d in drafts if d.get("source") == "model"),
        "tickets_by_priority": dict(Counter(t["priority"] for t in tickets)),
        "threads": len({r["meta"]["thread_id"] for r in reqs if isinstance(r.get("meta"), dict) and r["meta"].get("thread_id")}),
        "tokens_in": sum(int(r.get("tokens_in") or 0) for r in reqs),
        "tokens_out": sum(int(r.get("tokens_out") or 0) for r in reqs),
        "cost_usd": round(cost, 6),
        "cost_share_of_cap": round(cost / monthly_cap_usd, 6) if monthly_cap_usd else 0.0,
        "monthly_cap_usd": monthly_cap_usd,
        "latency_ms": {"avg": round(sum(durations) / len(durations)) if durations else 0, "p95": _p95(durations)},
        "by_intent": dict(Counter(r.get("intent", "?") for r in reqs if r.get("intent"))),
        "by_model": dict(Counter(r["model"] for r in reqs if r.get("model"))),
        "escalations_to_backup": sum(1 for e in events if e["event"] == "escalated"),
        "approvals": approvals,
        "overdue": approvals.get("overdue", 0),
    }
