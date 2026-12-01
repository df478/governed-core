"""Optional answer cache by meaning. A pack turns it on with a `cache:` block in config.yaml.

    cache:
      threshold: 0.95     # cosine needed to count as the same question
      ttl_hours: 24
      max_entries: 500
      embedder: rag       # reuse the RAG plugin's embedder ("hash" or a dotted path also work)

Safety rules, on purpose:
- Entries live in a scope (for example a role). A lookup never reads another scope, so a
  cached answer only reaches people who could read the same documents.
- Each entry carries a ``version`` (for example a digest of the indexed documents). A lookup
  with another version is a miss and drops the entry, so a changed document clears old answers.
- The cache decides nothing. The app chooses what is safe to store (for example only
  low-risk answers that needed no person).
"""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence


class CacheConfigError(ValueError):
    pass


@dataclass
class Entry:
    question: str
    vector: list[float]
    version: str
    value: Any
    at: float
    doc_ids: tuple[str, ...] = ()


@dataclass
class Hit:
    value: Any
    similarity: float
    question: str


@dataclass
class Stats:
    hits: int = 0
    misses: int = 0
    stored: int = 0
    dropped: int = 0

    def as_dict(self) -> dict[str, float]:
        total = self.hits + self.misses
        return {"hits": self.hits, "misses": self.misses, "stored": self.stored, "dropped": self.dropped,
                "hit_rate": round(self.hits / total, 4) if total else 0.0}


def _cos(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class SemanticCache:
    def __init__(
        self,
        embed: Callable[[Sequence[str]], list[list[float]]],
        threshold: float = 0.95,
        ttl_s: float = 24 * 3600,
        max_entries: int = 500,
        clock: Callable[[], float] = time.time,
    ):
        if not 0 < threshold <= 1:
            raise CacheConfigError("threshold must be in (0, 1]")
        if ttl_s <= 0 or max_entries < 1:
            raise CacheConfigError("ttl and max_entries must be positive")
        self._embed = embed
        self.threshold = threshold
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self.clock = clock
        self._scopes: dict[str, OrderedDict[int, Entry]] = {}
        self._next = 0
        self._lock = threading.Lock()
        self.stats = Stats()

    def lookup(self, question: str, scope: str, version: str) -> Hit | None:
        vec = self._embed([question])[0]
        now = self.clock()
        with self._lock:
            entries = self._scopes.get(scope, OrderedDict())
            best: tuple[float, int] | None = None
            for key, e in list(entries.items()):
                if e.version != version or now - e.at > self.ttl_s:
                    del entries[key]
                    self.stats.dropped += 1
                    continue
                s = _cos(vec, e.vector)
                if s >= self.threshold and (best is None or s > best[0]):
                    best = (s, key)
            if best is None:
                self.stats.misses += 1
                return None
            entries.move_to_end(best[1])
            self.stats.hits += 1
            e = entries[best[1]]
            return Hit(e.value, best[0], e.question)

    def store(self, question: str, scope: str, version: str, value: Any, doc_ids: Sequence[str] = ()) -> None:
        vec = self._embed([question])[0]
        with self._lock:
            entries = self._scopes.setdefault(scope, OrderedDict())
            self._next += 1
            entries[self._next] = Entry(question, vec, version, value, self.clock(), tuple(doc_ids))
            self.stats.stored += 1
            while len(entries) > self.max_entries:
                entries.popitem(last=False)
                self.stats.dropped += 1

    def invalidate_doc(self, doc_id: str) -> int:
        """Drop every answer that cited ``doc_id``. Returns how many were dropped."""
        n = 0
        with self._lock:
            for entries in self._scopes.values():
                for key in [k for k, e in entries.items() if doc_id in e.doc_ids]:
                    del entries[key]
                    n += 1
            self.stats.dropped += n
        return n

    def clear(self) -> None:
        with self._lock:
            self.stats.dropped += sum(len(v) for v in self._scopes.values())
            self._scopes.clear()

    def size(self) -> int:
        with self._lock:
            return sum(len(v) for v in self._scopes.values())


@dataclass(frozen=True)
class CacheConfig:
    threshold: float = 0.95
    ttl_hours: float = 24
    max_entries: int = 500
    embedder: str = "rag"

    @classmethod
    def from_dict(cls, raw: Any) -> "CacheConfig":
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise CacheConfigError("cache must be a mapping")
        known = {"threshold", "ttl_hours", "max_entries", "embedder"}
        extra = set(raw) - known
        if extra:
            raise CacheConfigError(f"unknown key(s): {sorted(extra)}")
        return cls(**raw)


def build_cache(raw: Any, resolve: Callable[[str], Any], rag: Any = None) -> SemanticCache:
    cfg = CacheConfig.from_dict(raw)
    if cfg.embedder == "rag":
        if rag is None:
            raise CacheConfigError("embedder 'rag' needs the rag plugin in the same pack")
        embed = rag.embedder.embed
    elif cfg.embedder == "hash":
        from plugins.rag.embed import HashEmbedder

        embed = HashEmbedder().embed
    else:
        embed = resolve(cfg.embedder)().embed
    return SemanticCache(embed, float(cfg.threshold), float(cfg.ttl_hours) * 3600, int(cfg.max_entries))
