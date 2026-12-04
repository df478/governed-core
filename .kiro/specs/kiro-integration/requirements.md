# Kiro integration and product polish: Requirements

Goal: make the template easy to extend from Kiro itself, and make each answer explain itself.
No change to how a request is decided: every item below reads or reuses the existing controls.

## R1. Custom agents (`.kiro/agents/`)
1. `pack-builder` SHALL build a new app from a brief using the generator (R3), and SHALL NOT be able to write `core/`, `plugins/`, hooks or agents (deny rules).
2. `gate-keeper` SHALL run every test suite and release gate and SHALL NOT be able to write any file. It SHALL end with SHIP or FIX, quoting the numbers it read.
3. `governed-assistant` SHALL have only the MCP tools (R4), so it cannot answer from its own memory.

## R2. Hooks (`.kiro/hooks/`)
1. WHEN a prompt, document, pack config or golden set of an app is saved THEN that app's release gates SHALL run.
2. WHEN a spec's `requirements.md` is saved THEN the agent SHALL be asked to list gaps in its design and tasks, without editing.
3. WHEN the agent stops after changing an app or the core THEN the affected gates SHALL run, and a failure SHALL be sent back to the agent.
4. BEFORE a write tool runs on `core/**.py` or `plugins/**.py` THEN code (not comments) holding app words SHALL be blocked. A broken hook input SHALL never block.

## R3. Generator
1. `python -m scaffold <name>` SHALL write `app-<name>/` with a pack, a page, a golden set, gates and tests that pass at once.
2. It SHALL refuse a bad name, fewer than two roles, an approver role not in the roles, and an existing folder.

## R4. MCP server
1. A stdio MCP server SHALL expose: list_users, ask_compliance, ask_support, open_ticket, check_request, list_approvals, decide, explain_request, audit_verify.
2. Every tool SHALL go through the app's own routes, so roles, access, budget, review and audit are the same as on the page.
3. A bad argument SHALL be a tool error, never a crash. stdout SHALL carry only the protocol.

## R5. Show the path
1. `core/trace.py` SHALL turn an audit record into ordered stages with a status (ok, warn, stop, wait, skip). After the first stop, later stages SHALL be skip.
2. A held request and its resumes SHALL be shown as one chain.
3. WHILE a request waits for a person, the requester's view SHALL NOT show which documents were found. An auditor sees everything. Anyone else gets 404.

## R6. Pages
1. A project home page (`docs/index.html`) SHALL state the problem, who each app is for, and link to both apps.
2. Both app pages SHALL switch between English and Spanish. Answers, quotes, documents and what people typed SHALL NOT be translated.
3. Page scripts SHALL NOT parse server text as markup.

## Tasks

- [x] 1. Agents (R1), checked by `tests/test_hook_scripts.py::test_agent_files_have_a_header_and_a_prompt`
- [x] 2. Hooks (R2) and the guard script, `tests/test_hook_scripts.py` (12 tests, includes: core holds no app words today)
- [x] 3. MCP server (R4), `tests/test_mcp_server.py` over real stdio (7 tests)
- [x] 4. Generator and the web plugin (R3), `tests/test_scaffold.py` builds two apps and runs their own gates and tests
- [x] 5. Trace (R5): `core/trace.py` with a property test; routes and the panel in both apps; privacy tests in both apps
- [x] 6. Home page and language switch (R6), `tests/test_pages.py`
- [ ] 7. Check both pages in a browser (needs a person, or `127.0.0.1:8000` and `:8001` allowed in the browser settings)
- [ ] 8. Copy `mcp_server/mcp.json.example` to `.kiro/settings/mcp.json` (the agent may not write that config path)

## Found while building

| What | Fix |
|---|---|
| The trace property test: a record with a missing field crashed the explainer | Every field is read with a default; a damaged record still explains |
| The generator's own gate g2: a sample question shared 2 of 5 words with the open guide and got a false answer | Sample wording changed; the 30% rule stays |
| The core guard found "AML" in a RAG docstring example | Example changed to a generic one; a test now keeps core and plugins free of app words |

## R7. Kiro Crew app

1. The repository root SHALL be a Kiro Crew app (`app.json`) that installs with `kirocrew app install <repo url>`.
2. It SHALL add the MCP server (R4), an agent whose only tools are that server's, a skill with the demo flows, and a dashboard page.
3. The page SHALL link to the live demos, show whether each one answers, and open links in a new tab.
4. The MCP server SHALL still work when the installed app folder is read-only: its data then goes under the home folder.
5. Enabling SHALL keep Kiro Crew's trust prompt for third-party apps. The app SHALL NOT ask to turn it off.

- [x] 9. Kiro Crew app (R7): `app.json`, `agents/`, `skills/`, `ui/index.mjs`, `assets/icon.png`, `requirements.txt`; checked with a real `kirocrew app install`
- [ ] 10. Enable it in the dashboard and run one prompt through the agent (needs the owner's trust click)
