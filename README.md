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

Core (6 controls, plus `core/trace.py`) and five plugins (RAG, human review, answer cache, judge evals, web page) are built and tested, with an MCP server and an app generator. Planned: observability export.
`BedrockProvider` is written but not tested against the real service.

## Make a third app in one command

```powershell
.\.venv\Scripts\python -m scaffold hr --title "HR Helper" --roles employee,manager,hr_partner --approver-role hr_partner
cd app-hr; ..\.venv\Scripts\python -m pytest -q; ..\.venv\Scripts\python evals\run_evals.py
```

It writes `app-hr/` with a pack, a page (the `plugins/web` plugin), a golden set, release gates and tests that pass at once.
The **pack-builder** agent (below) then fills it from a two-line brief.

## Show the path

Every answer in both apps has a **Show the path through the controls** panel: input checks, budget, cache, search,
workflow, model, tools, human review, output checks and the audit hash, drawn from the real audit record (`core/trace.py`).
While a request waits for a person, the requester's view hides which documents were found.

## Use it from Kiro (MCP)

`mcp_server/governed_mcp.py` exposes both apps as 9 MCP tools (ask, check, approve, explain, verify), going through the
apps' own routes, so an agent gets exactly the rules a person on the page gets. Copy `mcp_server/mcp.json.example` to
`.kiro/settings/mcp.json` once; see `mcp_server/README.md`.

## Built with Kiro

The full write-up is in [KIRO.md](KIRO.md). Everything is in `.kiro/`:

| Part | What it does |
|---|---|
| `specs/` | 6 specs (core, rag, hitl, both apps, Kiro integration). Every task ends with passing tests. |
| `steering/` | 7 files: what is generic, what belongs to each app, mistakes the tests found. |
| `hooks/` | Tests on save; release gates when a prompt, document or golden set changes; a spec-sync agent prompt when requirements change; gates before the agent says "done"; a `PreToolUse` guard that blocks app words in `core/` and `plugins/`. |
| `agents/` | **pack-builder** (builds a new app, may not write the core), **gate-keeper** (runs every gate, cannot edit, gives SHIP or FIX), **governed-assistant** (answers only through the MCP tools). |

Both pages have an **ES / EN** switch. The project home page is `docs/index.html`.

MIT License.

## Apps built on the core

| App | Folder | What it is |
|---|---|---|
| Compliance Assistant | `app-compliance/` | Web app: policy questions with sources, review queue, ops and audit views. Port 8000. See its README. |
| Internal Support Copilot | `app-support/` | Chat app: IT steps from procedures, ticket drafts, access changes approved by a support lead. Port 8001. See its README. |

### What each pack changes

Both apps run on the same core with no edits. Everything below lives in each app's folder.

| | Compliance Assistant | Support Copilot |
|---|---|---|
| Documents | 10 invented policy files: two disagree, one is out of date | 11 invented IT procedure and runbook files |
| Roles | 6 (operations to legal) | 4 (employee to IT admin) |
| Workflow steps | 9: classify, cache, retrieve, conflict, generate, verify, action, decide, abstain | 11: classify, open ticket, cache, rewrite, retrieve, steps, verify, action, ticket draft, decide, no evidence |
| Model output | Cited answer | Cited steps, or a ticket as JSON checked by a schema |
| Memory | None (one question) | Thread of the last 6 turns, via `Request.meta` |
| Tools | `open_doc_review`, `create_exception_request` (approval) | `create_ticket`, `grant_access` and `reset_account` (approval) |
| Approver | Compliance officer, 4 h, then backup | Support lead, 2 h, then backup |
| Release gates | Leaks, high risk held, citations, abstain | Leaks, actions held, citations, draft schema, priority |

Shared plugins: `rag` (access-filtered hybrid search), `hitl` (review queue), `cache` (answer cache), `evals` (judge scores).
