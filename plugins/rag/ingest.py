"""R1 + R2: read documents, chunk, hash, and sync the store."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from plugins.rag.access import AccessPolicy
from plugins.rag.chunking import split
from plugins.rag.embed import Embedder
from plugins.rag.store import Store
from plugins.rag.types import Chunk, IngestReport

REQUIRED = ("doc_id", "title", "version", "is_current", "owner", "access_level", "allowed_roles")
_ROLE = re.compile(r"^[\w.\-]+$")
_FRONT = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)(.*)\Z", re.DOTALL)
SUFFIXES = {".md", ".txt"}


class IngestError(Exception):
    pass


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ParsedDoc:
    path: str
    meta: dict
    body: str
    hash_document: str

    @property
    def doc_key(self) -> str:
        return f"{self.meta['doc_id']}@{self.meta['version']}"


def parse_document(path: Path, raw: bytes, policy: AccessPolicy) -> ParsedDoc:
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise IngestError("not valid UTF-8") from None
    m = _FRONT.match(text)
    if not m:
        raise IngestError("missing front matter (--- block)")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise IngestError(f"bad front matter: {e}") from None
    if not isinstance(meta, dict):
        raise IngestError("front matter must be a mapping")
    for key in REQUIRED:
        if key not in meta:
            raise IngestError(f"missing field: {key}")
    if not isinstance(meta["is_current"], bool):
        raise IngestError("is_current must be true or false")
    roles = meta["allowed_roles"]
    if not isinstance(roles, list) or not all(isinstance(r, str) and _ROLE.match(r) for r in roles):
        raise IngestError("allowed_roles must be a list of simple names")
    if meta["access_level"] not in policy.access_levels:
        raise IngestError(f"unknown access_level: {meta['access_level']!r}")
    tags = meta.get("tags") or {}
    if not isinstance(tags, dict):
        raise IngestError("tags must be a mapping")
    meta = {
        **{k: str(meta[k]) for k in ("doc_id", "title", "version", "owner", "access_level")},
        "is_current": meta["is_current"],
        "allowed_roles": tuple(roles),
        "tags": {str(k): str(v) for k, v in tags.items()},
    }
    return ParsedDoc(str(path), meta, m.group(2), hashlib.sha256(raw).hexdigest())


def make_chunks(doc: ParsedDoc, chunk_chars: int, overlap: int) -> list[Chunk]:
    out: list[Chunk] = []
    for n, text in enumerate(split(doc.body, chunk_chars, overlap)):
        out.append(
            Chunk(
                chunk_id=f"{doc.doc_key}::{n}",
                doc_id=doc.meta["doc_id"],
                title=doc.meta["title"],
                version=doc.meta["version"],
                is_current=doc.meta["is_current"],
                text=text,
                owner=doc.meta["owner"],
                access_level=doc.meta["access_level"],
                allowed_roles=doc.meta["allowed_roles"],
                tags=doc.meta["tags"],
                hash_chunk=sha(text),
                hash_document=doc.hash_document,
            )
        )
    return out


def ingest_folder(
    folder: Path,
    store: Store,
    embedder: Embedder,
    policy: AccessPolicy,
    chunk_chars: int = 800,
    overlap: int = 80,
) -> IngestReport:
    report = IngestReport()
    docs: dict[str, ParsedDoc] = {}
    for p in sorted(x for x in folder.rglob("*") if x.is_file() and x.suffix.lower() in SUFFIXES):
        try:
            doc = parse_document(p, p.read_bytes(), policy)
        except IngestError as e:
            report.rejected.append((str(p), str(e)))
            continue
        if doc.doc_key in docs:
            report.rejected.append((str(p), f"duplicate doc_id+version: {doc.doc_key}"))
            continue
        docs[doc.doc_key] = doc

    # Drop repeated chunks across the whole corpus, in a fixed order, so the result
    # does not depend on file order. Same text with other access rules is NOT a duplicate.
    seen: dict[tuple, str] = {}
    kept: dict[str, list[Chunk]] = {}
    for key in sorted(docs):
        kept[key] = []
        for c in make_chunks(docs[key], chunk_chars, overlap):
            sig = (c.hash_chunk, c.is_current, c.access_level, tuple(sorted(c.allowed_roles)))
            if sig in seen:
                report.duplicates.append((c.chunk_id, seen[sig]))
            else:
                seen[sig] = c.chunk_id
                kept[key].append(c)

    existing = store.fingerprints()
    for key in sorted(docs):
        fp = sha(docs[key].hash_document + "|" + ",".join(c.chunk_id for c in kept[key]))
        if key in existing and existing[key] == fp:
            report.skipped.append(key)
            continue
        vectors = embedder.embed([c.search_text for c in kept[key]]) if kept[key] else []
        store.replace_document(key, fp, kept[key], vectors)
        (report.updated if key in existing else report.added).append(key)
    for key in sorted(set(existing) - set(docs)):
        store.delete_document(key)
        report.removed.append(key)
    return report
