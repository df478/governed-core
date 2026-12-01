"""RAG types. Generic words only: documents, chunks, access labels."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping


@dataclass(frozen=True)
class AccessContext:
    """Who is asking. ``attributes`` is reserved for attribute rules (ABAC); only ``role`` is used now."""

    role: str
    attributes: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str  # "<doc_id>@<version>::<n>"
    doc_id: str
    title: str
    version: str
    is_current: bool
    text: str
    owner: str
    access_level: str
    allowed_roles: tuple[str, ...]
    hash_chunk: str
    hash_document: str
    tags: Mapping[str, str] = field(default_factory=dict)

    @property
    def doc_key(self) -> str:
        return f"{self.doc_id}@{self.version}"

    @property
    def search_text(self) -> str:
        """What is matched and embedded: the title helps ("AML thresholds") when the body does not repeat it."""
        return f"{self.title}\n{self.text}"


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float  # fused score
    bm25_rank: int | None = None
    vector_rank: int | None = None
    similarity: float | None = None  # cosine to the question, when the vector search found it


@dataclass(frozen=True)
class Source:
    doc_id: str
    title: str
    version: str
    chunk_id: str
    evidence: str


@dataclass(frozen=True)
class Conflict:
    topic: str
    sources: tuple[Source, ...]


@dataclass(frozen=True)
class Evidence:
    context: str
    sources: tuple[Source, ...]
    hits: tuple[Hit, ...]
    conflict: Conflict | None = None


@dataclass(frozen=True)
class NoEvidence:
    # "no_access_or_no_match": nothing readable matched (also what an empty index gives)
    # "weak": readable matches exist but score too low
    reason: str


@dataclass
class IngestReport:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    rejected: list[tuple[str, str]] = field(default_factory=list)  # (path, reason)
    duplicates: list[tuple[str, str]] = field(default_factory=list)  # (dropped chunk, kept chunk)


@dataclass(frozen=True)
class CitationReport:
    unknown_markers: tuple[str, ...]
    uncited_sources: tuple[str, ...]
    uncited_sentences: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not (self.unknown_markers or self.uncited_sentences)
