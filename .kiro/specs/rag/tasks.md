# RAG plugin: Tasks

Each task ends with passing tests. Run `python -m pytest -q`.

- [x] 1. Core hook-up (smallest core change)
  - [x] 1.1 `StepContext.services`, `ctx.service(name)`, `StepContext.extra`
  - [x] 1.2 `Governed` merges `extra` into the audit record
  - [x] 1.3 Test: a step writes `extra`, the audit line holds it
- [x] 2. Types and access (R3)
  - [x] 2.1 `plugins/rag/types.py`, `access.py` (`readable`, deny by default)
  - [x] 2.2 Property tests: unknown role never reads; level order holds
- [x] 3. Chunking (R1.3)
  - [x] 3.1 Heading split, size split, overlap
  - [x] 3.2 Property tests: coverage, size cap, no heading crossing
- [x] 4. Embedder, BM25, fusion (R4)
  - [x] 4.1 `HashEmbedder`, `bm25.py`, `fuse.py`
  - [x] 4.2 Property tests: no duplicates, size cap, double-first stays first
- [x] 5. Store (R3.2, R4.3)
  - [x] 5.1 `MemoryStore` with filter inside `search`, lock around `replace_document`
  - [x] 5.2 `SqliteStore` with the same tests (shared test suite for any `Store`)
  - [x] 5.3 Property tests: leakage zero; old versions hidden
- [x] 6. Ingest and sync (R1, R2)
  - [x] 6.1 Front matter parse, required fields, per-file reject
  - [x] 6.2 Hash sync: add, update, remove, skip, duplicates, report
  - [x] 6.3 Property tests: idempotent, order-free, no old chunk after replace
- [x] 7. Evidence and citations (R5, R6)
  - [x] 7.1 Sufficiency, `NoEvidence` reasons, conflict flag
  - [x] 7.2 Context builder with `[S1]` markers, `verify_citations`
  - [x] 7.3 Property tests: markers match sources; invented markers found
- [x] 8. Facade and config (R7)
  - [x] 8.1 `Rag.search`, `Rag.ingest`, `build_rag(config)`; audit `extra`
  - [x] 8.2 `pack.py` loads `rag:` and registers service `rag`; clear `PackError` on bad config
  - [x] 8.3 End-to-end test: example pack with `docs/`, one allowed question, one denied, one with no evidence
- [x] 9. Kiro setup
  - [x] 9.1 Steering `rag.md`: access-first rule, never call an LLM in the plugin
  - [x] 9.2 Hook: on save in `plugins/rag/`, run `pytest tests/rag -q`
- [ ] 10. Later (not now): PDF loader, real embedder adapter, hosted store adapter, semantic cache with access in the key
