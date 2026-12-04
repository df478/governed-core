# How Kiro was used

Governed Core was built in **Kiro Crew** (the dashboard agent with memory, tools and hooks) from an empty folder to a template, five plugins, two apps, an MCP server, an app generator and a Kiro Crew app, with 456 tests. Everything Kiro used lives in [`.kiro/`](.kiro/), committed with the code.

Watch it working in 3 minutes: [youtu.be/WtFejrKsejU](https://youtu.be/WtFejrKsejU).

The strategy in one line: **write the rule down before the code, make a machine check every rule, and let real failures change the spec.**

| Kiro feature | In this repo | What it changed |
|---|---|---|
| Specs | 6 specs, 5 with requirements, design and tasks | Every task ends with passing tests; each design ends with a "changes made while building" table |
| Steering | 7 files | Kept the core generic across two very different apps |
| Hooks | 11 hooks in 4 files, 3 trigger types | Tests, release gates and a write guard run without being asked |
| Custom agents | 3 agents | A builder that cannot touch the core, a reviewer that cannot edit, an assistant that cannot answer from memory |
| MCP | 1 server we wrote, 9 tools | Kiro asks the apps under the same rules as a person on the page |
| Kiro Crew app | `app.json` at the repo root | One install adds the MCP server, an agent, a skill and a dashboard page |
| Property-based tests | 41 property tests (Hypothesis) | Found 5 bugs that the unit tests missed |

---

## 1. Kiro surfaces

- **Kiro Crew** did the building: specs, code, tests, commits, live runs against Groq, and design work from mockups. Its memory carried decisions across days (for example "bank words stay in app 1", "the requester never sees a held draft"), so later sessions did not re-open settled choices.
- **Kiro Crew is also where it runs.** The repo is a Kiro Crew app (section 9): `kirocrew app install` adds the tools, the agent, a skill and a page to anyone's dashboard.
- **Kiro IDE / CLI** are the targets of the custom agents and the MCP config in `.kiro/agents/` and `.kiro/settings/mcp.json`, so anyone who opens the repo in Kiro gets the same agents and tools.
- The difference we felt: Crew is best for long, multi-step work with memory (a spec, then 12 tasks, then a real-model run, then fixes); the IDE agents are best as narrow, permission-limited helpers inside the repo.

## 2. Spec-driven development

Specs are in [`.kiro/specs/`](.kiro/specs/): `core`, `rag`, `hitl` (human review), `app-compliance`, `app-support`, `kiro-integration`.

**Structure we used for every spec:**

1. `requirements.md`: numbered requirements (R1, R2...) in EARS style ("WHEN ... THEN the app SHALL ..."), plus a scenario table. App 1's 10 scenarios came straight from the brief and each became one test.
2. `design.md`: the request path, types, config, exact rules for edge cases (resume after approval, SLA sweep), and the list of property tests to write.
3. `tasks.md`: ordered tasks, each one ending in passing tests. Tasks that need a person are left unchecked with the reason ("check in a browser", "needs the user's account").
4. **"Changes made while building"**: a table at the end of each design. When the build proved the spec wrong, the spec was changed to match, with the reason. Example from the RAG spec: *"Score threshold only → added `min_coverage` (0.3) and a stop-word list. One shared word ('year') produced a false answer."*

**Versus vibe coding.** The specs forced the hard questions before any code: Who may approve their own request? (Nobody.) What does a requester see while an answer waits? (A status, never the draft.) What happens if the review queue cannot save? (An error, never the draft.) Those rules became tests, and the tests held when the code changed later. The second app was specced in one pass and needed only **one** small core change (`Request.meta`), because the first spec had already drawn the line between core and pack.

## 3. Steering

Seven files in [`.kiro/steering/`](.kiro/steering/):

| File | Inclusion | Rule it enforces |
|---|---|---|
| `product.md` | always | The core has no domain words; failures are values, not exceptions; one audit record per request |
| `structure.md`, `tech.md` | always | Where code goes; Python, no build step, no API keys in the default demo |
| `rag.md`, `hitl.md` | when those plugins are edited | Access filter before scoring; resume rules |
| `app-compliance.md`, `app-support.md` | `fileMatch` on each app folder | Domain words stay in the app; the page uses `textContent` only; thread history is never request text |

**The strategy that made the biggest difference: write mistakes into steering.** When a test found that `BaseException.args` silently replaced our tool arguments, the rule went into `hitl.md` the same hour, and it never happened again. Steering became a list of "we already learned this" rules, not style advice.

## 4. Agent hooks

Eleven hooks in [`.kiro/hooks/`](.kiro/hooks/), using three triggers:

| Trigger | Hook | Workflow it automates |
|---|---|---|
| `PostFileSave` | Run the right test suite (core, RAG, review, app 1, app 2) | Fast feedback on every save, scoped to what changed |
| `PostFileSave` | Run an app's **release gates** when a prompt, document, config or golden case changes | A prompt edit can break answers without breaking a unit test; the golden set catches it |
| `PostFileSave` | Secret scan | No API key ever reached a commit (we used real Groq keys during the build) |
| `PostFileSave` (agent action) | When a `requirements.md` changes, ask the agent to list gaps in its design and tasks | Keeps specs in step without editing them blindly |
| `Stop` | Run the gates of any app changed this turn, and send failures back to the agent | The agent cannot report "done" with a broken gate |
| `PreToolUse` | **Block a write that puts app words into `core/` or `plugins/`** | Enforces the template's main rule even when the agent forgets the steering |

The `PreToolUse` guard is a small script (`scripts/hooks/guard_core_words.py`) with its own tests. Comments may mention a bank; code may not. On its first run it found the word "AML" in a RAG docstring example, which we fixed, and a test now keeps the core free of app words.

## 5. Custom agents

Three agents in [`.kiro/agents/`](.kiro/agents/), in Kiro's Markdown format with permission rules:

- **pack-builder**: builds a new app from a two-line brief using `python -m scaffold`. Its permissions **deny writes** to `core/`, `plugins/`, hooks and agents, so it cannot "fix" the template to make an app work. It must make the new app's release gates pass, and may never lower a gate to do it.
- **gate-keeper**: a read-only release reviewer. It **cannot write any file**. It runs every suite and gate, checks the diff against steering (domain words in core, a side-effect tool marked safe, a held draft leaking), and ends with **SHIP** or **FIX**, quoting the numbers it read.
- **governed-assistant**: its only tools are the MCP tools below, so it **cannot answer from its own memory**. If the tool says "no evidence" or "waiting for review", that is the answer.

The design idea: each agent is defined as much by what it may *not* do as by its prompt.

## 6. MCP

We wrote an MCP server, [`mcp_server/governed_mcp.py`](mcp_server/governed_mcp.py) (standard library only, stdio, JSON-RPC), with 9 tools: `list_users`, `ask_compliance`, `ask_support`, `open_ticket`, `check_request`, `list_approvals`, `decide`, `explain_request`, `audit_verify`.

The important choice: **every tool calls the app's own web routes in process**. Nothing is re-implemented, so an agent gets exactly what a person on the page gets: the same role filter, budget, human review and audit record. As Bruno (finance), asking for the AML thresholds through MCP gives "no evidence", because Bruno may not read that file, and the agent has no way around it. A held access request stays held until a support lead approves it through `decide`, and the requester cannot approve their own.

This turns the project's claim ("any AI client can be governed") from a slide into something Kiro itself demonstrates. Tests talk to the server over real stdio (`tests/test_mcp_server.py`).

## 7. Property-based testing

41 property tests with Hypothesis. The properties we chose are the promises the product makes:

| Property | Requirement |
|---|---|
| No search, under any role, any corpus, any wording, returns a chunk that role may not read | Access filter (RAG R3) |
| A user with no access gets the same answer as an empty index | Hidden files stay hidden |
| Risk can rise during a run, never fall | Core R9 |
| An approval allows the exact tool call once; other arguments pause again | Human review |
| `Request.meta` survives hold and resume | Support app R10 |
| A rule-built ticket draft is always valid | Support app R4 |
| No conversation turn of one user is ever returned to another | Threads R1 |
| Any audit record, even a damaged one, explains without crashing | Path panel |

**Bugs the property tests found that unit tests missed:**

1. **False answers from one shared word.** A question and an unrelated policy shared only "year", and that counted as evidence. Fix: a stop-word list and a rule that a hit must share 30% of the question's words.
2. **Rate limit counted twice** per request in the core budget.
3. **Ticket validation order.** Length limits ran before clean-up, so 9 empty "steps tried" or a redacted text could fail a valid draft.
4. **The path explainer crashed** on an audit record with a missing field.
5. **A meaning-only search hit scored 1/61**, under the evidence threshold, so meaning search could never answer alone (found by the multi-query property test).

## 8. Experimentation

- **Real models, not only the demo model.** We ran both apps against Groq (`gpt-oss-20b` / `gpt-oss-120b`). It exposed bugs the keyless demo model could never show: the model writes `...breach. [S1]` (mark after the period), sometimes after a narrow no-break space (U+202F), so the citation rule held good answers. It also showed Groq's firewall blocking Python's default User-Agent (403), a retired model (404) and the free-tier rate limit (429). Each became a fix and a test.
- **Judge scores.** A second model (`gpt-oss-120b`) scored faithfulness, context precision and answer relevancy. Compliance answers sent to staff scored **1.00** faithfulness; every weak draft had been held for a person.
- **Thresholds set by gates, not by eye.** Local meaning search (MiniLM) first used `min_similarity` 0.45; the release gates showed it answered two "no evidence" cases from a related but wrong document. 0.55 failed, 0.60 passed, we shipped 0.65.
- **Ideas reused from two of the author's bootcamp projects**: hybrid search with re-ranking, a semantic answer cache, multi-query rewriting and RAGAS-style metrics, each added as an optional plugin, never inside the core.
- **Design from mockups.** Screens were designed in Google Stitch, saved in `designs/`, and applied to plain HTML and CSS with local fonts (no CDN, no build step).

## 9. A Kiro Crew app

The repository root is a **Kiro Crew app**: [`app.json`](app.json) is its manifest. One command installs it:

```bash
kirocrew app install https://github.com/df478/governed-core.git
```

| Part | File | What it adds |
|---|---|---|
| MCP server `governed-core` | `mcp_server/governed_mcp.py` | The 9 tools; read-only ones are auto-approved |
| Agent `governed-assistant` | `agents/governed-assistant.json` | Its only tools are the app's, so it cannot answer from memory |
| Skill `governed-core` | `skills/governed-core/SKILL.md` | The demo people, the six flows, how to report results |
| Page **Governed Core** | `ui/index.mjs` | Live demo links with status, prompts to copy, the tool list |
| Icon | `assets/icon.png` | The ghost, in the apps' teal and navy |
| Packages | `requirements.txt` | Kiro Crew installs them for the app on first start |

![The Governed Core page inside the Kiro Crew dashboard](docs/images/kirocrew-app.png)

*The app's page in the Kiro Crew dashboard: live demo links with their status, the project links, and prompts to try with the agent.*

![The Governed Core entry in the Kiro Crew sidebar](docs/images/kirocrew-app-sidebar.png)

*Once enabled, the app gets its own ghost entry in the dashboard's sidebar.*

The app reuses everything above: the same server the tests talk to, the same rules as the web pages. We scaffolded it with `kirocrew app init`, then checked it with a real `kirocrew app install` (`installed governed-core v0.1.0`). Enabling it asks the owner to trust a third-party app, which is the right default for code that runs on their machine. One change made it installable anywhere: the MCP server writes its audit files inside the repo when it can, and under the home folder when the app folder is read-only.

## 10. Kiro powers

We did not use Kiro powers in this build. The equivalent "bundled expertise" came from steering, the agents' permission rules, and the MCP server we wrote.

---

**Numbers in this file were read from the repo:** the test runs (core 285, compliance 97 with 5 opt-in model tests skipped, support 74), `.kiro/hooks/*.json` (11 hooks), and `evals/judge_report.json`.
