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

## Run the two apps

Install once, from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pip install -e "app-compliance[dev]" -e "app-support[dev]"
```

Then start each app in its own terminal:

```powershell
cd app-compliance; ..\.venv\Scripts\python -m compliance_app --demo    # http://127.0.0.1:8000
```
```powershell
cd app-support;    ..\.venv\Scripts\python -m support_app --demo       # http://127.0.0.1:8001
```

With no key, both apps use a built-in **demo model** that answers by quoting the documents. Everything else
(roles, search, review, audit) is real. For a real AI model, add a free Groq key below.

## Use a real model with Groq (free)

[Groq](https://groq.com) runs open models with a free tier. You need a free account and an API key. No card is needed.

### 1. Create the key

1. Open [console.groq.com](https://console.groq.com) and sign in (Google, GitHub or email).
2. Go to [console.groq.com/keys](https://console.groq.com/keys).
3. Click **Create API Key**, give it a name (for example `governed-core`), and click **Submit**.
4. **Copy the key now.** It starts with `gsk_` and Groq shows it only once. If you lose it, delete it and make a new one.

### 2. Give the key to the app

The key is read from an environment variable in the terminal that starts the app. **Never put it in a file in this
repository** (a hook scans every save for keys, but do not rely on it).

**Windows PowerShell:**

```powershell
cd app-compliance
$env:GROQ_API_KEY = "gsk_..."        # your key
$env:COMPLIANCE_LLM = "groq"
..\.venv\Scripts\python -m compliance_app --demo
```

```powershell
cd app-support
$env:GROQ_API_KEY = "gsk_..."
$env:SUPPORT_LLM = "groq"
..\.venv\Scripts\python -m support_app --demo
```

**macOS / Linux / Git Bash:**

```bash
cd app-compliance
export GROQ_API_KEY="gsk_..."
export COMPLIANCE_LLM=groq
../.venv/Scripts/python -m compliance_app --demo      # on macOS/Linux: ../.venv/bin/python
```

The variables last only for that terminal window. Close it and they are gone.

### 3. Check it works

The badge at the top right of the page changes from **extractive demo model (no keys)** to
**live model: Groq (free tier)**. If it says **WARNING: GROQ_API_KEY is not set**, the key was set in another terminal.

| App | Small model (low risk) | Large model (medium and high risk) |
|---|---|---|
| Both | `openai/gpt-oss-20b` | `openai/gpt-oss-120b` |

To try other Groq models: `$env:LLM_MODEL_SMALL = "..."` and `$env:LLM_MODEL_BIG = "..."` (see [console.groq.com/docs/models](https://console.groq.com/docs/models)).

### 4. Optional extras with a real model

| Turn on | Command (same terminal) | What it does |
|---|---|---|
| Meaning search | `$env:COMPLIANCE_SEMANTIC = "1"` or `$env:SUPPORT_SEMANTIC = "1"` | Local MiniLM search; questions in Spanish find English documents. Install first: `.\.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu` then `.\.venv\Scripts\python -m pip install -e ".[semantic]"` (about 560 MB the first time) |
| Multi-query | on by default with Groq (`COMPLIANCE_MULTI_QUERY` / `SUPPORT_MULTI_QUERY` = 0 to 5) | The model rewrites the question before the search |
| Judge scores | `..\.venv\Scripts\python evals\judge_evals.py` inside an app folder | Faithfulness, context precision and answer relevancy, judged by `openai/gpt-oss-120b` |
| Release gates with Groq | `..\.venv\Scripts\python evals\run_evals.py` with the variables set | The same safety gates, with real answers |

### If something goes wrong

The page shows **Service unavailable**. The reason is in the last audit line:

```powershell
Get-Content audit\compliance.jsonl -Tail 1 | Select-String -Pattern 'HTTP \d+[^"]*'     # in app-compliance
Get-Content audit\support.jsonl -Tail 1 | Select-String -Pattern 'HTTP \d+[^"]*'        # in app-support
```

| Error | Meaning | Fix |
|---|---|---|
| `HTTP 401` | The key is wrong or deleted | Make a new key; set `GROQ_API_KEY` again |
| `HTTP 404` | Groq retired that model | Set `LLM_MODEL_SMALL` / `LLM_MODEL_BIG` to a current model |
| `HTTP 429` | Free-tier limit (requests per minute) | Wait a minute; the evals already pause between cases |
| `... is not set` | No key in this terminal | Set `GROQ_API_KEY` in the same window that starts the app |

**Safety:** if a key is ever shown on screen, pasted in a chat or committed, delete it at
[console.groq.com/keys](https://console.groq.com/keys) and make a new one. The demo documents are invented, so
sending them to Groq is fine; a real company should use an approved model.

Hugging Face works the same way: `$env:HF_TOKEN = "hf_..."` and `COMPLIANCE_LLM` / `SUPPORT_LLM` = `hf`.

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
