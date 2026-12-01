"""Monthly cost estimate, with the assumptions of the ADR and the prices of the brief.

    python scripts/cost_estimate.py [users ...]        (default: 500 750 1000)

The ADR computes 500 users from the formula below and scales the total in a straight line for 750 and 1000.
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

APP_DIR = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(APP_DIR.parent)]

from core.budget import Ledger  # noqa: E402

BASE_USERS = 500
QUERIES_PER_USER_DAY = 8
WORKDAYS = 22
TOKENS_IN, TOKENS_OUT = 1200, 500
MIX = {"claude-haiku": 0.90, "claude-sonnet": 0.10}
EMBED_PRICE = 0.02  # USD per 1M tokens (brief)
EMBED_TOKENS_M = 10.0 + 10.56  # corpus and updates, plus queries and helper calls (ADR)
MARGIN = 0.30  # retries, extra checks, multi-query, sampled evaluation
BUDGET = 2000.0


def prices() -> dict:
    cfg = yaml.safe_load((APP_DIR / "pack" / "config.yaml").read_text(encoding="utf-8"))
    return cfg["prices"]


def estimate(users: int) -> dict:
    ledger = Ledger(prices(), monthly_usd=BUDGET, per_user_usd=BUDGET, rate_per_min=10**9)
    queries = BASE_USERS * QUERIES_PER_USER_DAY * WORKDAYS
    parts = {}
    for model, share in MIX.items():
        n = queries * share
        parts[model] = ledger.cost(model, int(n * TOKENS_IN), int(n * TOKENS_OUT))
    parts["embeddings"] = EMBED_TOKENS_M * EMBED_PRICE
    subtotal = sum(parts.values())
    total_500 = subtotal * (1 + MARGIN)
    total = total_500 * users / BASE_USERS
    return {
        "users": users,
        "queries_per_month": users * QUERIES_PER_USER_DAY * WORKDAYS,
        "parts_at_500": {k: round(v, 2) for k, v in parts.items()},
        "subtotal_at_500": round(subtotal, 2),
        "total": round(total, 2),
        "share_of_budget": round(total / BUDGET, 4),
    }


def main(argv: list[str]) -> int:
    sizes = [int(a) for a in argv] or [500, 750, 1000]
    print(f"{'users':>6} {'queries/month':>14} {'total USD':>11} {'of USD 2000':>12}")
    for u in sizes:
        e = estimate(u)
        print(f"{u:>6} {e['queries_per_month']:>14,} {e['total']:>11,.2f} {e['share_of_budget']:>11.1%}")
    e = estimate(BASE_USERS)
    print(f"\nAt 500 users: {e['parts_at_500']} subtotal {e['subtotal_at_500']} + {MARGIN:.0%} margin")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
