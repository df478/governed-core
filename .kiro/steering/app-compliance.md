---
inclusion: fileMatch
fileMatchPattern: "app-compliance/**"
---
# Compliance app rules

- **Domain words stay in `app-compliance/`.** If the app needs something from the core, add it as a small generic feature in `core/` or `plugins/` with tests (see the "Changes made while building" notes in the specs). Never put "policy" or "bank" in the core.
- **The requester sees a status, never a held draft.** Only `present()` in `server.py` builds responses. It never returns `Pending.state`, a snapshot, a draft, or ticket contents.
- **Every value in `state.data` must be JSON-safe**: a held run is saved and resumed. Store sources as dicts, not objects.
- A step that holds a draft sets `state.data["draft"]`, `state.data["result"]`, `review_view`, and `goto = END`.
- The page puts server text in with `textContent` only. No `innerHTML`. A test enforces it.
- Roles and levels come from `pack/config.yaml`. The golden set (`evals/golden.yaml`) computes who may read what on its own, so a broken access check shows as a leak.
- The extractive model is a stand-in. Do not describe its answers as AI-written.
- Documents are invented. Do not add real regulations or real names.
