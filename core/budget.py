"""R3: spend tracking, quotas, rate limits, saver mode."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Callable, Mapping


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    mode: str = "normal"  # normal | saver
    reason: str = ""


class Ledger:
    def __init__(
        self,
        prices: Mapping[str, Mapping[str, float]],
        monthly_usd: float,
        per_user_usd: float,
        rate_per_min: int,
        saver_threshold: float = 0.8,
        clock: Callable[[], float] = time.time,
    ):
        self.prices = {m: dict(p) for m, p in prices.items()}
        self.monthly_usd = monthly_usd
        self.per_user_usd = per_user_usd
        self.rate_per_min = rate_per_min
        self.saver_threshold = saver_threshold
        self.clock = clock
        self.total = 0.0
        self.by_user: dict[str, float] = defaultdict(float)
        self._calls: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def cost(self, model: str, tokens_in: int, tokens_out: int) -> float:
        p = self.prices[model]
        return (max(tokens_in, 0) * p["in"] + max(tokens_out, 0) * p["out"]) / 1_000_000

    def add(self, user: str, model: str, tokens_in: int, tokens_out: int) -> float:
        c = self.cost(model, tokens_in, tokens_out)
        with self._lock:
            self.total += c
            self.by_user[user] += c
        return c

    def cheapest(self, models: list[str] | None = None) -> str:
        pool = [m for m in (models or self.prices) if m in self.prices]
        return min(pool, key=lambda m: self.prices[m]["in"] + self.prices[m]["out"])

    def mode(self) -> str:
        if self.total >= self.monthly_usd:
            return "exhausted"
        if self.total >= self.saver_threshold * self.monthly_usd:
            return "saver"
        return "normal"

    def check(self, user: str, critical: bool = False, record: bool = True) -> Verdict:
        """May this user make a request now? ``record=True`` also applies and counts the rate limit."""
        with self._lock:
            mode = self.mode()
            if mode == "exhausted" and not critical:
                return Verdict(False, "saver", "monthly_cap")
            if self.by_user[user] >= self.per_user_usd:
                return Verdict(False, "saver", "user_quota")
            if not record:  # mid-request re-check: cap and quota only, the request already counted
                return Verdict(True, "normal" if mode == "normal" else "saver")
            now = self.clock()
            calls = self._calls[user]
            while calls and now - calls[0] >= 60:
                calls.popleft()
            if len(calls) >= self.rate_per_min:
                return Verdict(False, "saver", "rate_limit")
            if record:
                calls.append(now)
            return Verdict(True, "normal" if mode == "normal" else "saver")
