"""Optional RAG plugin. A pack turns it on with a `rag:` block in config.yaml."""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

from plugins.rag.access import AccessFilter, AccessPolicy
from plugins.rag.bm25 import tokenize
from plugins.rag.embed import Embedder, HashEmbedder
from plugins.rag.evidence import assess, verify_citations
from plugins.rag.fuse import rrf
from plugins.rag.ingest import ingest_folder
from plugins.rag.store import MemoryStore, SqliteStore, Store
from plugins.rag.types import (
    AccessContext,
    Chunk,
    CitationReport,
    Conflict,
    Evidence,
    Hit,
    IngestReport,
    NoEvidence,
    Source,
)

__all__ = [
    "Rag",
    "RagConfig",
    "RagConfigError",
    "build_rag",
    "AccessContext",
    "AccessPolicy",
    "Chunk",
    "Hit",
    "Source",
    "Conflict",
    "Evidence",
    "NoEvidence",
    "IngestReport",
    "CitationReport",
    "MemoryStore",
    "SqliteStore",
    "HashEmbedder",
    "verify_citations",
]


class RagConfigError(ValueError):
    pass


class Reranker(Protocol):
    def rerank(self, query: str, hits: list[Hit]) -> list[Hit]: ...


@dataclass(frozen=True)
class RagConfig:
    levels: Mapping[str, int]
    access_levels: Mapping[str, int]
    docs: str | None = None
    store: str = "memory"
    embedder: str = "hash"
    reranker: str | None = None
    chunk_chars: int = 800
    overlap: int = 80
    top_k: int = 5
    rerank_k: int = 20
    rrf_k: int = 60
    min_hits: int = 1
    min_score: float = 0.02
    min_coverage: float = 0.3
    max_context_chars: int = 4000

    @classmethod
    def from_dict(cls, raw: Any) -> "RagConfig":
        if not isinstance(raw, dict):
            raise RagConfigError("rag must be a mapping")
        known = {f.name for f in fields(cls)}
        extra = set(raw) - known
        if extra:
            raise RagConfigError(f"unknown key(s): {sorted(extra)}")
        for key in ("levels", "access_levels"):
            v = raw.get(key)
            if not isinstance(v, dict) or not v or not all(isinstance(n, int) for n in v.values()):
                raise RagConfigError(f"'{key}' must be a mapping of name -> integer")
        cfg = cls(**raw)
        for key in ("chunk_chars", "top_k", "rerank_k", "rrf_k", "max_context_chars"):
            if not isinstance(getattr(cfg, key), int) or getattr(cfg, key) < 1:
                raise RagConfigError(f"'{key}' must be an integer >= 1")
        if not isinstance(cfg.overlap, int) or not 0 <= cfg.overlap < cfg.chunk_chars:
            raise RagConfigError("'overlap' must be an integer from 0 to chunk_chars - 1")
        if cfg.rerank_k < cfg.top_k:
            raise RagConfigError("'rerank_k' must be >= 'top_k'")
        if not isinstance(cfg.min_hits, int) or cfg.min_hits < 0 or cfg.min_score < 0:
            raise RagConfigError("'min_hits' and 'min_score' must not be negative")
        if not 0 <= cfg.min_coverage <= 1:
            raise RagConfigError("'min_coverage' must be between 0 and 1")
        return cfg


def coverage(query_tokens: set[str], text: str) -> float:
    """Share of the question's words found in the chunk."""
    return len(query_tokens & set(tokenize(text))) / len(query_tokens) if query_tokens else 0.0


class Rag:
    def __init__(
        self,
        cfg: RagConfig,
        store: Store | None = None,
        embedder: Embedder | None = None,
        reranker: Reranker | None = None,
    ):
        self.cfg = cfg
        self.store = store if store is not None else MemoryStore()
        self.embedder = embedder if embedder is not None else HashEmbedder()
        self.reranker = reranker
        self.policy = AccessPolicy(dict(cfg.levels), dict(cfg.access_levels))
        self.last_report: IngestReport | None = None

    def ingest(self, folder: str | Path) -> IngestReport:
        self.last_report = ingest_folder(
            Path(folder), self.store, self.embedder, self.policy, self.cfg.chunk_chars, self.cfg.overlap
        )
        return self.last_report

    def search(
        self,
        query: str,
        access: AccessContext,
        *,
        include_old: bool = False,
        audit: dict | None = None,
        top_k: int | None = None,
    ) -> Evidence | NoEvidence:
        """Find evidence this user may read. ``audit`` is ``ctx.extra`` of the step.
        ``top_k`` overrides the configured value for this call (a wider second try)."""
        c = self.cfg
        if top_k is not None:
            c = dataclasses.replace(c, top_k=top_k, rerank_k=max(c.rerank_k, top_k))
        qvec = self.embedder.embed([query])[0]
        flt = AccessFilter(access.role, self.policy)
        bm, vec = self.store.search(query, qvec, flt, include_old, c.rerank_k)
        ranked = rrf([[x.chunk_id for x, _ in bm], [x.chunk_id for x, _ in vec]], c.rrf_k)
        by_id = {x.chunk_id: x for x, _ in bm + vec}
        bm_rank = {x.chunk_id: i for i, (x, _) in enumerate(bm, 1)}
        vec_rank = {x.chunk_id: i for i, (x, _) in enumerate(vec, 1)}
        hits = [
            Hit(by_id[i], s, bm_rank.get(i), vec_rank.get(i)) for i, s in ranked[: c.rerank_k]
        ]
        if self.reranker and hits:
            hits = list(self.reranker.rerank(query, hits))
        if hits:
            # Drop hits that share too few of the question's words (a lone word like "year" is not evidence).
            qtokens = set(tokenize(query))
            hits = [h for h in hits if coverage(qtokens, h.chunk.search_text) >= c.min_coverage]
            result = (
                assess(hits[: c.top_k], c.min_hits, c.min_score, c.max_context_chars)
                if hits
                else NoEvidence("weak")
            )
        else:
            result = NoEvidence("no_access_or_no_match")
        if audit is not None:
            self._audit(audit, access, result, len(by_id))
        return result

    def _audit(self, audit: dict, access: AccessContext, result: Evidence | NoEvidence, candidates: int) -> None:
        audit["access"] = {"role": access.role, "attributes": dict(access.attributes)}
        docs = audit.setdefault("documents", [])
        if isinstance(result, Evidence):
            docs.extend(
                {"doc_id": h.chunk.doc_id, "version": h.chunk.version, "chunk_id": h.chunk.chunk_id, "score": round(h.score, 6)}
                for h in result.hits
            )
        # Real counts go to the audit only. The caller sees one reason for "nothing readable" (R3.4).
        audit.setdefault("retrieval", []).append(
            {
                "result": "evidence" if isinstance(result, Evidence) else "no_evidence",
                "reason": getattr(result, "reason", ""),
                "candidates": candidates,
                "indexed_chunks": self.store.count(),
                "conflict": bool(isinstance(result, Evidence) and result.conflict),
            }
        )

    def verify_citations(self, answer: str, sources: Sequence[Source]) -> CitationReport:
        return verify_citations(answer, sources)

    def leakage_check(self, queries: Sequence[str], access: AccessContext) -> list[str]:
        """Chunk ids returned to ``access`` that its role may not read. Must always be empty."""
        bad: list[str] = []
        for q in queries:
            for old in (False, True):
                res = self.search(q, access, include_old=old)
                if isinstance(res, Evidence):
                    bad += [h.chunk.chunk_id for h in res.hits if not self.policy.readable(h.chunk, access.role)]
        return sorted(set(bad))


def build_rag(raw_cfg: Any, root: Path, resolve: Callable[[str], Any]) -> Rag:
    cfg = RagConfig.from_dict(raw_cfg)
    if cfg.store == "memory":
        store: Store = MemoryStore()
    elif cfg.store.startswith("sqlite:"):
        path = cfg.store[len("sqlite:") :]
        store = SqliteStore(path if path == ":memory:" or Path(path).is_absolute() else str(root / path))
    elif "." in cfg.store:
        store = resolve(cfg.store)()
    else:
        raise RagConfigError(f"unknown store: {cfg.store!r}")
    if cfg.embedder == "hash":
        embedder: Embedder = HashEmbedder()
    elif "." in cfg.embedder:
        embedder = resolve(cfg.embedder)()
    else:
        raise RagConfigError(f"unknown embedder: {cfg.embedder!r}")
    reranker = resolve(cfg.reranker)() if cfg.reranker else None
    rag = Rag(cfg, store, embedder, reranker)
    if cfg.docs:
        folder = root / cfg.docs
        if not folder.is_dir():
            raise RagConfigError(f"docs folder not found: {folder}")
        rag.ingest(folder)
    return rag
