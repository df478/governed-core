# Governed Core

A small Python template that gives any AI app six controls: **providers + router, guardrails, budget, audit, workflow, prompts**.
An app is a *pack*: one folder with a config, prompts and a few functions. The core never changes.

```
request -> guardrails(in) -> budget -> workflow(prompts -> router -> provider) -> guardrails(out) -> audit -> result
```

## Try it (no API keys)

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest -q
```

```python
from core import Governed, Request, load_pack

gov = Governed(load_pack("packs/example"))
print(gov.handle(Request(user="ana", role="staff", text="What are the opening hours?")))
print(gov.audit.verify())   # hash chain check
```

## The six controls

| Control | Does |
|---|---|
| `providers` + `router` | One `Provider` interface. Pick model by risk, retry, fall back, else `Unavailable`. |
| `guardrails` | Input and output checks: injection, PII, length. Your own checks plug in by name. |
| `budget` | Monthly cap, per-user quota, rate limit, saver mode at 80%, only `critical` past 100%. |
| `audit` | Append-only JSONL with a hash chain. `verify()` finds the first bad line. |
| `workflow` | Named steps, tool allowlist, approval pause for side-effect tools, step cap. |
| `prompts` | Versioned files with a checked header. Unknown variables are rejected. |

## RAG plugin (optional)

Add a `rag:` block to a pack and call `ctx.service("rag").search(question, AccessContext(role), audit=ctx.extra)` in a step.
Access is checked before search, weak evidence returns `NoEvidence`, and every search is audited. See `packs/rag_example/`.

## Human review plugin (optional)

Add a `hitl:` block to a pack. A run that pauses (a step sets `needs_approval`, or a side-effect tool is called) becomes a ticket for a named approver with a deadline and a backup.
`plugins.hitl.review(gov, ticket_id, approver, "approve" | "correct" | "reject")` decides it and continues the run. A late sweep moves tickets to the backup, then marks them overdue. It never answers for anyone. See `packs/hitl_example/`.

## Make an app

Copy `packs/example/` and edit:

- `config.yaml`: models, routing, prices, budget, guardrails, steps, tools
- `prompts/*.vN.md`: prompt text with a header (`version`, `owner`, `models`, `variables`)
- `steps.py`, `tools.py`: your logic

A bad pack fails at startup with the file and key in the message.

## Status

Core (6 controls), the RAG plugin and the human review plugin are built and tested. Planned plugins, each with its own spec: evals, observability.
`BedrockProvider` is written but not tested against the real service.

## Built with Kiro

Specs, steering and hooks are in `.kiro/`. See `.kiro/specs/core/`.

MIT License.

## Apps built on the core

| App | Folder | What it is |
|---|---|---|
| Compliance Assistant | `app-compliance/` | Web app: policy questions with sources, review queue, ops and audit views. See its README. |
