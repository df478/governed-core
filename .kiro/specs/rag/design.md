# RAG plugin: Design

## Path of one search

```
step -> rag.search(query, AccessContext)
          |
          1. filter  (role + level + is_current)   <- inside the store, before scoring
          2. BM25 list   +   vector list
          3. fuse (RRF) -> optional rerank -> top_k
          4. enough evidence?  no -> NoEvidence
          5. conflict check, build context + sources
          6. write documents to audit `extra`
          -> Evidence | NoEvidence
```

## Layout

```
plugins/rag/
  __init__.py     Rag (facade), build_rag(config)
  types.py        Chunk, Hit, Source, Evidence, NoEvidence, AccessContext, IngestReport
  ingest.py       load, front matter, chunk, hash, sync
  chunking.py     split by heading, then size, with overlap
  store.py        Store protocol, MemoryStore (default), SqliteStore (file)
  bm25.py         small BM25 (no deps)
  embed.py        Embedder protocol, HashEmbedder (no deps, deterministic)
  fuse.py         reciprocal rank fusion
  evidence.py     sufficiency, conflict flag, context, citations
  access.py       level check, leakage_check
tests/rag/
packs/example/docs/   tiny corpus used by tests
```

## Key types

```python
@dataclass(frozen=True)
class AccessContext: role: str; attributes: Mapping[str, str] = {}

@dataclass(frozen=True)
class Chunk:
    chunk_id: str; doc_id: str; title: str; version: str; is_current: bool
    text: str; owner: str; access_level: str; allowed_roles: tuple[str, ...]
    tags: Mapping[str, str]; hash_chunk: str; hash_document: str

@dataclass(frozen=True)
class Hit: chunk: Chunk; score: float; bm25_rank: int | None; vector_rank: int | None
@dataclass(frozen=True)
class Source: doc_id; title; version; chunk_id; evidence: str

Evidence(context: str, sources: list[Source], hits: list[Hit], conflict: Conflict | None)
NoEvidence(reason: str)      # "empty_index" | "no_access_or_no_match" | "weak"
```

`no_access_or_no_match` is one reason on purpose (R3.4).

## Interfaces (the plug points)

```python
class Embedder(Protocol):
    dim: int
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...

class Store(Protocol):
    def replace_document(self, doc_id: str, chunks: list[Chunk], vectors: list[list[float]]) -> None
    def delete_document(self, doc_id: str) -> None
    def doc_hashes(self) -> dict[str, str]
    def search(self, query_text: str, query_vec: list[float], access: AccessFilter,
               include_old: bool, limit: int) -> tuple[list[tuple[Chunk, float]], list[tuple[Chunk, float]]]
        # (bm25 list, vector list), both already filtered

class Reranker(Protocol):
    def rerank(self, query: str, hits: list[Hit]) -> list[Hit]
```

`Store.search` takes the filter. A store that cannot filter inside the query does not implement the protocol.

## Config (`rag:` in pack `config.yaml`)

```yaml
rag:
  docs: docs/
  store: memory            # memory | sqlite:audit/rag.db | module.Factory
  embedder: hash           # hash | module.Factory
  chunk_chars: 800
  overlap: 80
  top_k: 5
  rerank_k: 20
  rrf_k: 60
  min_hits: 1
  min_score: 0.02
  max_context_chars: 4000
  levels: { staff: 1, manager: 2, admin: 3 }   # role -> highest access_level number
  access_levels: { public: 0, internal: 1, restricted: 2, secret: 3 }
```

## Access rule, exactly

```
readable(chunk, role) =
    role in chunk.allowed_roles
    and access_levels[chunk.access_level] <= levels[role]
```
Unknown role or unknown level means not readable (deny by default).

## Decisions

| Choice | Why | Cost |
|---|---|---|
| Filter inside `Store.search` | The only way to meet "never scored" | Each store must implement it |
| RRF, not score mixing | BM25 and cosine scores are not on one scale | Lose raw score meaning |
| `HashEmbedder` default | Judges run it with no keys; tests are stable | Weak meaning match. Real embedder is one line in config |
| Plugin never calls an LLM | Keeps cost and risk in the core's budget and audit path | Steps do the judging |
| Conflict = flag by `topic` tag | Cheap and explicit | Finds only tagged conflicts. Deeper checks are a later plugin |
| One `no_access_or_no_match` reason | Hides that a secret document exists | Harder to debug. Audit keeps the real counts |
| Replace a document in one call | No half-updated index | Store needs a transaction (lock for memory, tx for sqlite) |

## Core changes (small, listed so they are reviewed)

1. `StepContext.services: dict[str, Any]`, and `ctx.service(name)`. `Governed` fills it from the pack.
2. `StepContext.extra: dict`, merged into the audit record. `Rag.search` writes `documents` and `access` there.
3. `pack.py`: if `rag:` exists, call `plugins.rag.build_rag(...)` and register it as service `rag`.

## Properties to test (Hypothesis)

| Part | Property |
|---|---|
| access | For any corpus, role and query, every returned chunk is readable. `leakage_check` reports 0. |
| access | An unknown role never gets a hit. |
| access | Result for a user with no readable chunks equals the result for an empty index (same type and reason). |
| chunking | Joined chunks cover the text. No chunk is longer than `chunk_chars` plus overlap. No chunk crosses a heading. |
| sync | Ingest twice with no change: second report is all `skipped`. Ingest order does not change the final index. |
| sync | After replace, no chunk of the old version remains. |
| fuse | Output has no duplicate chunk. Output size is at most `top_k`. A chunk ranked first in both lists is ranked first. |
| search | `is_current=false` chunks never appear unless `include_old=True`. |
| citations | Every marker in the context exists in `sources`. `verify_citations` finds every invented marker. |

## Changes made while building (the code is the truth where it differs above)

| Spec said | Built | Why |
|---|---|---|
| `Store.replace_document(doc_id, chunks, vectors)` | `replace_document(doc_key, fingerprint, chunks, vectors)`, plus `fingerprints()` and `count()` | One document file = `doc_id@version`. The fingerprint (file hash + kept chunk ids) lets ingest skip unchanged files even after cross-file dedup. |
| `chunk_id = <doc_id>::<n>` | `<doc_id>@<version>::<n>` | Old and current versions of one document must not collide. |
| Dedup by `hash_chunk` | Dedup key is `(hash_chunk, is_current, access_level, allowed_roles)` | Same text with other access rules is not a duplicate. Otherwise a restricted copy could hide a public one. |
| Reasons: `empty_index`, `no_access_or_no_match`, `weak` | Only `no_access_or_no_match` and `weak` | An empty index and "nothing readable" must look the same (R3.4). |
| Score threshold only | Added `min_coverage` (0.3) and a small stop-word list + plural strip in the tokenizer | One shared word ("year") produced a false answer and a false conflict. English and Spanish stop-words only. |
| BM25 over the whole index | BM25 statistics come only from the chunks the user may read | Counts from hidden text would leak through scores. Test: `test_filter_runs_before_scoring`. |
| `rag.search(query, access)` | `rag.search(query, access, audit=ctx.extra)` | The step passes its audit dict. |
| One wording per search | `rag.search_many(queries, ...)`; `search` calls it with one query | Multi-query. Each wording is fused on its own and a chunk keeps its best score, so `min_score` means the same. Dividing by the number of wordings dropped real hits under `min_score` (caught by `test_rewrites_find_what_the_user_words_miss`). |
| Word coverage is the only gate | Optional `min_similarity`: a hit also passes on cosine alone, in the coverage filter and in `assess` | A vector-only hit has a fused score of 1/61 = 0.016, under `min_score`, so meaning matches were always "weak" (caught by `test_meaning_hit_passes_only_when_min_similarity_is_set`). Value 0.65 set by the app's release gates: 0.55 answered two "no evidence" cases. |
| `Hit(chunk, score, bm25_rank, vector_rank)` | Plus `similarity` | Needed by `min_similarity`. |
| Hash embedder only | `plugins.rag.st_models.MiniLMEmbedder` and `CrossEncoderReranker`, optional extra `[semantic]` | Local models, no key. The re-ranker reorders and keeps the fused scores. |

Known limits: BM25 and cosine are computed per query over the readable chunks (fine for thousands, not millions). `HashEmbedder` matches words, not meaning. Conflict detection needs a `topic` tag. Replacing a document file that now fails to parse removes it from the index (report shows `removed` and `rejected`).
