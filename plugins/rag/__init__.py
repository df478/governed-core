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
    # Off by default. With a meaning embedder, a hit also passes when its cosine to the question
    # reaches this value, even if it shares few words (another language, other wording).
    min_similarity: float | None = None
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
        if cfg.min_similarity is not None and not (
            isinstance(cfg.min_similarity, (int, float)) and 0 < cfg.min_similarity <= 1
        ):
            raise RagConfigError("'min_similarity' must be between 0 (exclusive) and 1")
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
        return self.search_many([query], access, include_old=include_old, audit=audit, top_k=top_k)

    def search_many(
        self,
        queries: Sequence[str],
        access: AccessContext,
        *,
        include_old: bool = False,
        audit: dict | None = None,
        top_k: int | None = None,
    ) -> Evidence | NoEvidence:
        """Like ``search``, for several wordings of one question (multi-query). The first one is
        the user's own words. Every wording goes through the same access filter, and all the
        rankings are merged with rank fusion. The re-ranker reads the first wording."""
        queries = [q for q in dict.fromkeys(q.strip() for q in queries) if q]
        if not queries:
            raise ValueError("search needs at least one query")
        c = self.cfg
        if top_k is not None:
            c = dataclasses.replace(c, top_k=top_k, rerank_k=max(c.rerank_k, top_k))
        flt = AccessFilter(access.role, self.policy)
        rankings: list[list[str]] = []
        by_id: dict[str, Chunk] = {}
        bm_rank: dict[str, int] = {}
        vec_rank: dict[str, int] = {}
        sim: dict[str, float] = {}
        for qvec, q in zip(self.embedder.embed(queries), queries):
            bm, vec = self.store.search(q, qvec, flt, include_old, c.rerank_k)
            rankings += [[x.chunk_id for x, _ in bm], [x.chunk_id for x, _ in vec]]
            for i, (x, _) in enumerate(bm, 1):
                by_id[x.chunk_id] = x
                bm_rank[x.chunk_id] = min(i, bm_rank.get(x.chunk_id, i))
            for i, (x, s) in enumerate(vec, 1):
                by_id[x.chunk_id] = x
                vec_rank[x.chunk_id] = min(i, vec_rank.get(x.chunk_id, i))
                sim[x.chunk_id] = max(s, sim.get(x.chunk_id, s))
        # Each wording is fused on its own (keyword + vector). A chunk keeps its best wording's
        # score, so the scale (and min_score) means the same as a single query; ties go to the
        # chunk that more wordings found.
        best: dict[str, float] = {}
        total: dict[str, float] = {}
        for j in range(0, len(rankings), 2):
            for ident, s in rrf(rankings[j : j + 2], c.rrf_k):
                best[ident] = max(s, best.get(ident, 0.0))
                total[ident] = total.get(ident, 0.0) + s
        ranked = sorted(best.items(), key=lambda kv: (-kv[1], -total[kv[0]], kv[0]))
        hits = [
            Hit(by_id[i], s, bm_rank.get(i), vec_rank.get(i), sim.get(i)) for i, s in ranked[: c.rerank_k]
        ]
        if self.reranker and hits:
            hits = list(self.reranker.rerank(queries[0], hits))
        if hits:
            # Drop hits that share too few of the question's words (a lone word like "year" is not
            # evidence), unless the meaning model says they are close enough (min_similarity).
            qtokens = [set(tokenize(q)) for q in queries]

            def strong(h: Hit) -> bool:
                if max(coverage(t, h.chunk.search_text) for t in qtokens) >= c.min_coverage:
                    return True
                return c.min_similarity is not None and (h.similarity or 0.0) >= c.min_similarity

            hits = [h for h in hits if strong(h)]
            result = (
                assess(hits[: c.top_k], c.min_hits, c.min_score, c.max_context_chars, c.min_similarity)
                if hits
                else NoEvidence("weak")
            )
        else:
            result = NoEvidence("no_access_or_no_match")
        if audit is not None:
            self._audit(audit, access, result, len(by_id), len(queries))
        return result

    def _audit(
        self, audit: dict, access: AccessContext, result: Evidence | NoEvidence, candidates: int, queries: int = 1
    ) -> None:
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
                "queries": queries,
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
