# RAG plugin: Requirements

RAG is an optional plugin (`plugins/rag/`). A pack turns it on with a `rag:` block in `config.yaml`. The core stays domain-free: the plugin knows "documents", "chunks" and "access labels", never "policy" or "ticket".

## Scope rules

- Runs with no API keys and no server: a local store and a `HashEmbedder` ship with the plugin.
- Real embedders and vector stores plug in behind two small interfaces (`Embedder`, `Store`).
- Access filtering happens **before** search, never after.
- If the evidence is weak, the plugin says so. It never fills the gap.

## R1. Ingest

User story: As an app builder, I point the plugin at a folder and get a searchable index.

1. WHEN `ingest(folder)` runs THEN the plugin SHALL read `.md` and `.txt` files. Other formats come through a `Loader` plugin point.
2. Each document SHALL have a header (front matter) with `doc_id`, `title`, `version`, `is_current`, `owner`, `access_level`, `allowed_roles`, and optional free `tags`.
3. THE plugin SHALL split text by headings first, then by size (`chunk_chars`, default 800, `overlap` default 80). A chunk SHALL never cross a heading.
4. Each chunk SHALL carry the document metadata plus `chunk_id` (`<doc_id>::<n>`), `hash_chunk` and `hash_document`.
5. IF a document header lacks a required field THEN ingest SHALL reject that file with its path and the field name. Other files SHALL still load.

## R2. Incremental sync

1. WHEN ingest runs again THEN the plugin SHALL skip documents whose `hash_document` did not change.
2. WHEN a document changed THEN the plugin SHALL replace all its chunks in one step. No old and new chunks SHALL be visible together.
3. WHEN a document file is gone THEN the plugin SHALL remove its chunks.
4. WHEN two chunks have the same `hash_chunk` THEN the plugin SHALL keep one and record the other as a duplicate.
5. EVERY ingest SHALL return a report: added, updated, removed, skipped, rejected, duplicates.

## R3. Access filter (pre-retrieval)

User story: As an owner, a user never sees text they may not read.

1. THE plugin SHALL accept an `AccessContext(role, attributes)` on every search.
2. THE filter SHALL run inside the store query. Chunks the user may not read SHALL never be scored, ranked or returned.
3. A chunk SHALL be readable only if `role` is in `allowed_roles` AND `access_level` is not above the role's level in `rag.levels`.
4. IF the filter leaves no chunks THEN the result SHALL be `NoEvidence`, the same as an empty index. It SHALL NOT reveal that a hidden document exists.
5. THE plugin SHALL expose `leakage_check(queries, ctx)`: it reports any returned chunk the user may not read. It SHALL always report zero.

## R4. Hybrid search

1. Search SHALL combine BM25 (keywords, ids, codes) and vector similarity.
2. THE plugin SHALL merge both lists with reciprocal rank fusion (`k` default 60).
3. BY default only chunks with `is_current=true` SHALL be searched. A caller MAY pass `include_old=True`, and then each hit SHALL show its version.
4. THE plugin SHALL support an optional `Reranker` (default: none). With one, it re-scores the top `rerank_k`.
5. Search SHALL return at most `top_k` hits (default 5). Each hit SHALL hold: chunk, text, scores, and the document `version`.

## R5. Evidence check and abstain

1. AFTER search the plugin SHALL judge if the evidence is enough: at least `min_hits` hits with fused score above `min_score`, each sharing at least `min_coverage` (default 0.3) of the question's words after removing filler words. (Added during build: one shared word such as "year" matched unrelated documents.)
2. IF not enough THEN the result SHALL be `NoEvidence(reason)`. It SHALL NOT be an empty `Evidence`.
3. IF two hits come from different documents or versions and carry the same `topic` tag but different text THEN the result SHALL set `conflict=True` and list both sources. The plugin only flags it. A step or a human decides.
4. THE plugin SHALL NOT call an LLM. Judging text is a step's job.

## R6. Context and citations

1. THE plugin SHALL build a context string from hits, each marked `[S1]`, `[S2]` and so on, within `max_context_chars`.
2. Each source SHALL hold `doc_id`, `title`, `version`, `chunk_id`, `evidence` (the quoted text).
3. `verify_citations(answer, sources)` SHALL return the markers in the answer that match no source, and the sources never cited.
4. IF an answer has a claim sentence with no marker THEN `verify_citations` SHALL list it as `uncited`.
5. A step MAY use these to block or send to approval. The plugin only reports.

## R7. Core hook-up

1. A pack SHALL reach the plugin as `ctx.service("rag")`.
2. EVERY search SHALL add to the audit record: `documents` (doc_id, version, chunk_id, score) and the access context used.
3. A search with no evidence SHALL still be audited.
4. The core SHALL need only two small changes: a `services` dict on the step context, and an `extra` dict merged into the audit record.

## Out of scope

OCR and PDF parsing, query rewrite with an LLM, semantic cache, a hosted vector DB adapter. Each can plug in later.
