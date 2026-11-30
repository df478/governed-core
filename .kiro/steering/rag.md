---
inclusion: fileMatch
fileMatchPattern: "plugins/rag/**"
---
# RAG plugin rules

- **Access first.** The access filter runs inside `Store.search`, before any scoring. Never fetch then filter. BM25 statistics must come from readable chunks only.
- **Deny by default.** Unknown role, unknown level or a role missing from `allowed_roles` means not readable.
- **One face for "nothing".** An empty index and "nothing you may read" return the same `NoEvidence("no_access_or_no_match")`. Real counts go to the audit record only.
- **No LLM in the plugin.** It finds and reports. Steps judge, and every model call stays in the core budget and audit path.
- **Generic words.** No domain terms in `plugins/rag/`. Domain tags such as `topic` come from documents.
- **Every search is audited**, including empty ones: pass `audit=ctx.extra`.
- A new store must pass `tests/rag/test_rag_store.py` unchanged.
