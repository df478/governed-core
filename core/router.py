"""R1: pick a model by risk, retry, fall back, and never invent an answer."""
from __future__ import annotations

import time
from typing import Callable, Mapping, Sequence

from core.providers import Provider
from core.types import Response, Unavailable


class Router:
    def __init__(
        self,
        providers: Mapping[str, Provider],
        approved: Sequence[str],
        routing: Mapping[str, str],
        fallback: Sequence[str] = (),
        retries: int = 2,
        timeout_s: float = 10.0,
        backoff_s: float = 0.2,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.providers = dict(providers)
        self.approved = tuple(approved)
        self.routing = dict(routing)
        self.fallback = tuple(fallback)
        self.retries = max(0, retries)
        self.timeout_s = timeout_s
        self.backoff_s = backoff_s
        self.sleep = sleep

    def candidates(self, risk: str, saver_model: str | None = None) -> list[str]:
        """Ordered model names to try. Only approved models with a provider appear."""
        # An unknown risk level is treated as the riskiest one.
        primary = self.routing.get(risk) or self.routing.get("high")
        order = ([saver_model] if saver_model else [primary]) + list(self.fallback)
        if saver_model and primary:
            order.append(primary)
        seen: list[str] = []
        for m in order:
            if m and m in self.approved and m in self.providers and m not in seen:
                seen.append(m)
        return seen

    def complete(
        self,
        prompt: str,
        risk: str = "low",
        max_tokens: int = 1024,
        saver_model: str | None = None,
        trace: list[dict] | None = None,
    ) -> Response | Unavailable:
        models = self.candidates(risk, saver_model)
        if not models:
            return Unavailable("no approved model")
        for model in models:
            for attempt in range(self.retries + 1):
                try:
                    resp = self.providers[model].complete(prompt, max_tokens, self.timeout_s)
                except Exception as e:  # a broken provider must not crash the run
                    if trace is not None:
                        trace.append(
                            {"event": "model_error", "model": model, "attempt": attempt, "error": str(e)}
                        )
                    if attempt < self.retries:
                        self.sleep(self.backoff_s * (2**attempt))
                    continue
                if trace is not None:
                    trace.append({"event": "model_ok", "model": model, "attempt": attempt})
                return resp
        return Unavailable("all models failed")
