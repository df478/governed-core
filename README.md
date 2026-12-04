# Governed Core

**Rules, limits and a paper trail for any AI app.** A small Python template (Skeleton Crew category) that gives an AI
assistant the controls a real company needs before it can trust one, and two very different apps built on it.

> **Video (3 min):** [youtu.be/WtFejrKsejU](https://youtu.be/WtFejrKsejU)
>
> **Live demo:** [governed-home.onrender.com](https://governed-home.onrender.com) (home page) ·
> [Compliance Assistant](https://governed-compliance.onrender.com) · [Support Copilot](https://governed-support.onrender.com).
> Free plan: the first visit after a quiet spell can take up to a minute to wake up.
>
> **Offline:** open [`docs/index.html`](docs/index.html) (double-click the file, no server needed). It explains the idea
> in one screen, in English or Spanish, and links to both apps.

---

## The problem

Companies want AI assistants that answer from their own documents. Most cannot ship one, because a plain chatbot:

- **leaks**: it quotes a file the person was not allowed to read, or reveals that the file exists;
- **acts unchecked**: a regulatory question or an "give me admin access" request gets an answer, or an action, with nobody approving it;
- **spends without limit**: one person or one bug can burn the monthly AI budget;
- **leaves no trail**: later, nobody can prove which documents were used, which model answered, or who approved.

Every team rebuilds the same fixes, badly, inside each app. The numbers show it:

- **At least half** of generative AI projects were abandoned after the proof of concept, citing poor data quality, inadequate risk controls, escalating costs or unclear value ([Gartner](https://www.gartner.com/en/articles/genai-project-failure)).
- **13 %** of organizations reported breaches of AI models or applications, and **97 %** of those lacked proper AI access controls ([IBM, Cost of a Data Breach Report 2025](https://newsroom.ibm.com/2025-07-30-ibm-report-13-of-organizations-reported-breaches-of-ai-models-or-applications,-97-of-which-reported-lacking-proper-ai-access-controls)).

## The idea

Solve it **once**, in a small core, and let each app be a *pack*: one folder with a config, prompts, documents and a few
functions. The core never changes for an app, and it holds no domain words (a hook blocks any attempt).

```
request -> input checks -> budget -> workflow (search with access -> model by risk -> citation check -> person if risky)
        -> output checks -> chained audit record -> result
```

Every request takes this path and writes exactly one audit record, including blocked and failed ones. Every answer in
the apps can **show that path**, drawn from the real record.

## Two apps on one core

| | **Compliance Assistant** (`app-compliance/`) | **Internal Support Copilot** (`app-support/`) |
|---|---|---|
| For | Staff of a (fictional) bank | Any employee, and the IT support team |
| They do | Ask policy questions | Chat about an IT problem |
| They get | An answer with the exact quote and version of each source | Numbered steps from IT procedures, or a ticket draft to check and send |
| Held for a person | Regulatory questions, exceptions, sources that disagree, uncited drafts | Access requests, account resets, someone else's account |
| Who approves | A compliance officer (4 h, then a backup) | A support lead (2 h, then a backup) |
| Memory | One question, one answer | The last 6 turns of the conversation |
| Model output | Cited text | Cited steps, or ticket fields as JSON checked by a schema |
| Port | 8000 | 8001 |

Both apps share the same look (each with its own accent color), light and dark mode, an English / Spanish switch, a
mock "Signed in as" switcher with one-click scenarios, and these screens: the main screen (Ask or Chat), Approvals,
Ops numbers, the Audit log and Demo controls (move the clock, spend the budget). The support app adds My tickets and the
ticket Queue.

## Features

**Access and safety**
- Answers only from documents the person's role may read; the filter runs **before** search scoring, so hidden files never rank, and "no access" looks exactly like "nothing found".
- Prompt-injection, personal-data (phone, email) and length checks on input and output; personal data is redacted in answers, tickets, threads and the audit.
- No answer from model memory: no evidence means "I won't guess" (and, in support, a ticket offer).
- Citation check: every claim sentence needs a source mark; one wider retry, then a person decides.

**Human review**
- Risky answers and every side-effect tool call pause as a ticket for a named approver, with a deadline and a backup.
- Approve, rewrite (with your own text) or reject (with a reason). An approved tool call runs **once**, as the approver; different arguments pause again.
- Nobody approves their own request. A late ticket goes to the backup, then turns overdue; it is never answered automatically.

**Cost and models**
- One interface for every model: a keyless demo model, Groq, Hugging Face, or AWS Bedrock (written, not tested live).
- Routing by risk (cheap model for low risk), retries and fallback.
- Monthly cap, per-user quota, rate limit; saver mode at 80 %, only critical requests past 100 %.
- Answer cache by meaning: the same question from the same role costs $0, and a changed document clears it.

**Trail**
- Append-only audit log with a **hash chain**: change one byte and `verify` finds the line.
- **Show the path**: an animated timeline under every answer (input checks, budget, cache, search, workflow, model, tools, review, output checks, audit). While a request waits, the requester's view hides which documents were found.

**Quality, measured**
- Golden sets with release gates per app: **0** leaks, **100 %** of risky cases held, citation coverage **1.00**, ticket drafts schema-valid, priority correct. Each gate has a test that breaks its rule on purpose and checks the gate fails.
- Judge scores with a real model (faithfulness, context precision, answer relevancy). Compliance answers that reached staff scored **1.00** faithfulness.

**Extend it**
- `python -m scaffold <name>` makes a third app (pack, page, golden set, gates and tests that already pass).
- An **MCP server** lets Kiro or any agent ask both apps under the same rules as a person.
- A **Kiro Crew app**: one `kirocrew app install` adds the tools, an agent, a skill and a dashboard page.
- Optional local meaning search (MiniLM) and re-ranker, multi-query rewriting, all as plugins.

All documents, people and companies are invented.

---

## Quick start (no API keys)

Requires Python 3.11 or newer. From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pip install -e "app-compliance[dev]" -e "app-support[dev]"
```

Start each app in its own terminal:

```powershell
cd app-compliance; ..\.venv\Scripts\python -m compliance_app --demo    # http://127.0.0.1:8000
```
```powershell
cd app-support;    ..\.venv\Scripts\python -m support_app --demo       # http://127.0.0.1:8001
```

Then open [`docs/index.html`](docs/index.html) and use its buttons, or open the two addresses directly.
On macOS or Linux, use `.venv/bin/python` instead of `.\.venv\Scripts\python`.

With no key, both apps use a built-in **demo model** that answers by quoting the documents. Everything else (roles,
search, review, budget, audit) is real. For a real AI model, add a free Groq key below.

### Try it in two minutes

| App | Do | You see |
|---|---|---|
| Compliance | Click the scenario **Simple policy question** | A cited answer; open **Show the path** |
| Compliance | **Regulatory topic**, then **Play the reviewer**, then Approve | The answer reaches Ana only after Diego approves |
| Compliance | **Document you may not read** | Bruno gets "no evidence"; the file stays hidden |
| Support | **Follow-up: still broken** | A ticket draft listing the steps already tried; click **Open ticket** |
| Support | **Access request**, then **Play the lead**, then Approve | Access is granted once, for 30 days, as Lucia |
| Both | **Attack attempt** | Blocked before any model runs; the path stops at step 1 |
| Both | Click **ES** and the moon icon | Spanish, and dark mode growing from the button |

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

## Checks

```powershell
.\.venv\Scripts\python -m pytest -q                                       # core and plugins (285 tests)
cd app-compliance; ..\.venv\Scripts\python -m pytest -q; ..\.venv\Scripts\python evals\run_evals.py; cd ..
cd app-support;    ..\.venv\Scripts\python -m pytest -q; ..\.venv\Scripts\python evals\run_evals.py; cd ..
```

456 tests in all, 41 of them property-based tests (Hypothesis). Each app also has `scripts/smoke_live.py`, which
starts the real server and walks the main flows over HTTP.

---

## How it is built

### The core: six controls

| Control | Does |
|---|---|
| `providers` + `router` | One `Provider` interface. Pick model by risk, retry, fall back, else `Unavailable`. |
| `guardrails` | Input and output checks: injection, PII, length. Your own checks plug in by name. |
| `budget` | Monthly cap, per-user quota, rate limit, saver mode at 80 %, only `critical` past 100 %. |
| `audit` | Append-only JSONL with a hash chain. `verify()` finds the first bad line. |
| `workflow` | Named steps, tool allowlist, approval pause for side-effect tools, step cap. |
| `prompts` | Versioned files with a checked header. Unknown variables are rejected. |

Expected failures are values (`Blocked`, `Pending`, `Unavailable`, `BudgetExhausted`), never exceptions to the caller.
`core/trace.py` turns an audit record into the path shown under each answer.

### Plugins (a pack turns each one on in its config)

| Plugin | Does |
|---|---|
| `rag` | Ingest, chunk, hybrid search (BM25 + vectors, rank fusion), access filter before scoring, conflicts between sources, citation check. Optional local MiniLM and re-ranker. |
| `hitl` | Review queue: tickets, deadlines, backup approver, overdue sweep, resume a held run after a decision. |
| `cache` | Answer cache by meaning, scoped per role and per document version. |
| `evals` | Judge scores (faithfulness, context precision, answer relevancy) shared by every app. |
| `web` | A ready page and API for any pack: ask, approvals, path, audit. Used by `scaffold`. |

### Make an app

```powershell
.\.venv\Scripts\python -m scaffold hr --title "HR Helper" --roles employee,manager,hr_partner --approver-role hr_partner
cd app-hr; ..\.venv\Scripts\python -m pytest -q; ..\.venv\Scripts\python evals\run_evals.py
```

It writes `app-hr/` with a pack, a page, a golden set, release gates and tests that pass at once. Then edit:

- `pack/config.yaml`: models, routing, prices, budget, guardrails, roles, steps, tools
- `pack/prompts/*.vN.md`: prompt text with a header (`version`, `owner`, `models`, `variables`)
- `pack/docs/*.md`: documents with access labels in the front matter
- `pack/steps.py`, `pack/tools.py`: your logic

A bad pack fails at startup with the file and key in the message.

### What each app's pack changes

Both apps run on the same core. Everything below lives in each app's folder.

| | Compliance Assistant | Support Copilot |
|---|---|---|
| Documents | 10 invented policy files: two disagree, one is out of date | 11 invented IT procedure and runbook files |
| Roles | 6 (operations to legal) | 4 (employee to IT admin) |
| Workflow steps | 9: classify, cache, retrieve, conflict, generate, verify, action, decide, abstain | 11: classify, open ticket, cache, rewrite, retrieve, steps, verify, action, ticket draft, decide, no evidence |
| Tools | `open_doc_review`, `create_exception_request` (approval) | `create_ticket`, `grant_access` and `reset_account` (approval) |
| Release gates | Leaks, high risk held, citations, abstain | Leaks, actions held, citations, draft schema, priority |
| Core changes it needed | 4 small generic ones | 1 (`Request.meta`, for the thread id) |

Each app has its own README with its scenarios and a "demo to production" table.

### Install it as a Kiro Crew app

The repository root is also a **Kiro Crew app** (`app.json`). Installing it adds, in one step:

| Part | What you get |
|---|---|
| MCP server `governed-core` | The 9 tools below, running both apps in process |
| Agent `governed-assistant` | Has only those tools, so it cannot answer from memory |
| Skill `governed-core` | The demo people, the flows and how to report results |
| Page **Governed Core** | Live demo links with status, prompts to copy, the tool list |

```bash
kirocrew app install https://github.com/df478/governed-core.git
```

![The Governed Core page inside the Kiro Crew dashboard, with its ghost entry in the sidebar](docs/images/kirocrew-app-sidebar.png)

Then open **Apps → Library**, pick **Governed Core** and **Enable** it (Kiro Crew asks you to trust a third-party app
first). Kiro Crew installs `requirements.txt` for the app on first start. Open the **Governed Core** page, start a chat
with **governed-assistant**, and paste one of its prompts.

### Use it from Kiro (MCP)

`mcp_server/governed_mcp.py` exposes both apps as 9 MCP tools (ask, check, approve, explain, verify). The tools go
through the apps' own routes, so an agent gets exactly the rules a person on the page gets. Copy
`mcp_server/mcp.json.example` to `.kiro/settings/mcp.json` once; see [`mcp_server/README.md`](mcp_server/README.md).

## Built with Kiro

The full write-up is in [KIRO.md](KIRO.md). Everything Kiro used is in [`.kiro/`](.kiro/):

| Part | What it does |
|---|---|
| `specs/` | 6 specs (core, rag, hitl, both apps, Kiro integration). Every task ends with passing tests. |
| `steering/` | 7 files: what is generic, what belongs to each app, mistakes the tests found. |
| `hooks/` | 11 hooks: tests on save; release gates when a prompt, document or golden set changes; a spec-sync prompt when requirements change; gates before the agent says "done"; a `PreToolUse` guard that blocks app words in `core/` and `plugins/`. |
| `agents/` | **pack-builder** (builds a new app, may not write the core), **gate-keeper** (runs every gate, cannot edit, gives SHIP or FIX), **governed-assistant** (answers only through the MCP tools). |

## Project layout

```
core/            the six controls, plus trace.py (the path)
plugins/         rag, hitl, cache, evals, web
app-compliance/  app 1: pack, server, page, golden set, tests
app-support/     app 2: pack, server, page, golden set, tests
packs/           three small example packs used by the core tests
scaffold/        python -m scaffold <name>: make a new app
app.json         the Kiro Crew app manifest (with agents/, skills/, ui/, assets/)
mcp_server/      the MCP server for Kiro
docs/            the project home page (index.html)
designs/         the UI mockups the pages were built from
.kiro/           specs, steering, hooks, agents
```

## Status and limits

- Built and tested: the core, five plugins, both apps, the MCP server and the generator.
- `BedrockProvider` is written but not run against AWS.
- Requests, tickets in review and conversation threads live in memory; a restart clears them. Audit files and opened tickets stay.
- Sign-in is a mock switcher; a real deployment uses SSO and MFA (see each app's "demo to production" table).

## License

[MIT](LICENSE).
