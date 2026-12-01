"""Stores. ``search`` applies the access filter BEFORE any scoring (R3.2)."""
from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import asdict
from typing import Protocol, Sequence

from plugins.rag import bm25
from plugins.rag.access import AccessFilter
from plugins.rag.types import Chunk

Scored = list[tuple[Chunk, float]]
MIN_SIM = 0.05  # vector hits below this are noise (hash collisions)


class Store(Protocol):
    def replace_document(self, doc_key: str, fingerprint: str, chunks: list[Chunk], vectors: list[list[float]]) -> None: ...
    def delete_document(self, doc_key: str) -> None: ...
    def fingerprints(self) -> dict[str, str]: ...
    def count(self) -> int: ...
    def search(
        self, query_text: str, query_vec: Sequence[float], access: AccessFilter, include_old: bool, limit: int
    ) -> tuple[Scored, Scored]:
        """Return (bm25 list, vector list), best first, already filtered."""
        ...


def _cos(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def rank(
    candidates: list[tuple[Chunk, Sequence[float]]], query_text: str, query_vec: Sequence[float], limit: int
) -> tuple[Scored, Scored]:
    """Score only the candidates given. The caller has already removed unreadable chunks."""
    kw = bm25.scores(query_text, [c.search_text for c, _ in candidates])
    bm = [(c, s) for (c, _), s in zip(candidates, kw) if s > 0]
    bm.sort(key=lambda x: (-x[1], x[0].chunk_id))
    vec = [(c, _cos(query_vec, v)) for c, v in candidates]
    vec = [(c, s) for c, s in vec if s >= MIN_SIM]
    vec.sort(key=lambda x: (-x[1], x[0].chunk_id))
    return bm[:limit], vec[:limit]


class MemoryStore:
    def __init__(self) -> None:
        self._docs: dict[str, tuple[str, list[Chunk], list[list[float]]]] = {}
        self._lock = threading.Lock()

    def replace_document(self, doc_key, fingerprint, chunks, vectors) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors differ in length")
        with self._lock:  # one swap: readers see the old chunks or the new ones, never both
            self._docs[doc_key] = (fingerprint, list(chunks), [list(v) for v in vectors])

    def delete_document(self, doc_key: str) -> None:
        with self._lock:
            self._docs.pop(doc_key, None)

    def fingerprints(self) -> dict[str, str]:
        with self._lock:
            return {k: v[0] for k, v in self._docs.items()}

    def count(self) -> int:
        with self._lock:
            return sum(len(v[1]) for v in self._docs.values())

    def search(self, query_text, query_vec, access, include_old, limit):
        with self._lock:
            snapshot = list(self._docs.values())
        candidates = [
            (c, v)
            for _, chunks, vectors in snapshot
            for c, v in zip(chunks, vectors)
            if (include_old or c.is_current) and access.allows(c)  # filter first
        ]
        return rank(candidates, query_text, query_vec, limit)


class SqliteStore:
    """Same behaviour as MemoryStore, kept in a file (or ``:memory:``)."""

    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.execute("CREATE TABLE IF NOT EXISTS docs (doc_key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)")
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS chunks (chunk_id TEXT PRIMARY KEY, doc_key TEXT NOT NULL, "
                "is_current INTEGER NOT NULL, allowed_roles TEXT NOT NULL, data TEXT NOT NULL, vector TEXT NOT NULL)"
            )

    @staticmethod
    def _to_chunk(data: str) -> Chunk:
        d = json.loads(data)
        d["allowed_roles"] = tuple(d["allowed_roles"])
        return Chunk(**d)

    def replace_document(self, doc_key, fingerprint, chunks, vectors) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors differ in length")
        with self._lock, self._db:  # one transaction
            self._db.execute("DELETE FROM chunks WHERE doc_key = ?", (doc_key,))
            self._db.executemany(
                "INSERT INTO chunks VALUES (?,?,?,?,?,?)",
                [
                    (
                        c.chunk_id,
                        doc_key,
                        int(c.is_current),
                        "," + ",".join(c.allowed_roles) + ",",
                        json.dumps(asdict(c)),
                        json.dumps(v),
                    )
                    for c, v in zip(chunks, vectors)
                ],
            )
            self._db.execute("INSERT OR REPLACE INTO docs VALUES (?,?)", (doc_key, fingerprint))

    def delete_document(self, doc_key: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM chunks WHERE doc_key = ?", (doc_key,))
            self._db.execute("DELETE FROM docs WHERE doc_key = ?", (doc_key,))

    def fingerprints(self) -> dict[str, str]:
        with self._lock:
            return dict(self._db.execute("SELECT doc_key, fingerprint FROM docs"))

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

    def search(self, query_text, query_vec, access, include_old, limit):
        with self._lock:
            rows = self._db.execute(
                "SELECT data, vector FROM chunks WHERE (? OR is_current = 1) AND instr(allowed_roles, ?) > 0",
                (int(include_old), f",{access.role},"),
            ).fetchall()
        candidates = []
        for data, vec in rows:
            c = self._to_chunk(data)
            if access.allows(c):  # level check, still before any scoring
                candidates.append((c, json.loads(vec)))
        return rank(candidates, query_text, query_vec, limit)
