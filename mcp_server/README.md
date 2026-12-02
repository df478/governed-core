# Governed Core MCP server

Kiro (or any MCP client) asks both apps through tools, under **the same rules** as a person on the
web page: the user's role filters the documents, risky answers wait for a person, the budget
applies, and every call writes an audit record. The server calls each app's own web routes in
process, so nothing is re-implemented.

## Turn it on in Kiro

1. Copy the example config into the workspace (once):

   ```powershell
   New-Item -ItemType Directory -Force .kiro\settings | Out-Null
   Copy-Item mcp_server\mcp.json.example .kiro\settings\mcp.json
   ```

   On macOS or Linux: `mkdir -p .kiro/settings && cp mcp_server/mcp.json.example .kiro/settings/mcp.json`

2. Make sure `python` on your PATH is the project's venv (activate `.venv`), or change `command` to the
   venv's Python.
3. In Kiro, open **MCP Servers**: `governed-core` shows 9 tools.
4. Switch to the custom agent **governed-assistant** (`.kiro/agents/governed-assistant.md`). Its only tools
   are these, so it cannot answer from its own memory.

## Tools

| Tool | Does |
|---|---|
| `list_users` | Demo users and roles, per app |
| `ask_compliance` | A policy question as a demo user; answer with sources, or held |
| `ask_support` | An IT message as a demo user; steps, a ticket draft, or a held action. `thread_id` continues a chat |
| `open_ticket` | Open a ticket from a draft (only the person who asked) |
| `check_request` | Status of an earlier request, for example after a person decided |
| `list_approvals` / `decide` | The reviewer side: approve, correct or reject. Nobody approves their own item |
| `explain_request` | The path one request took: input checks, budget, cache, search, workflow, model, tools, review, output checks, audit |
| `audit_verify` | Check the audit hash chain |

## Try it

Ask the governed-assistant agent: *"As Ana, how many hours do I have to report a suspected breach? Then explain the request."*
Then: *"As Bruno, what are the AML thresholds?"*: the tool says no evidence, because Bruno's role may not read that file, and the agent cannot fill the gap from memory.

Audit files and tool data go to `audit/mcp/` (git-ignored). Tests: `tests/test_mcp_server.py` talks to the server over real stdio.
