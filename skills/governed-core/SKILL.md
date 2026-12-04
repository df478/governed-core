---
name: governed-core
description: How to use the Governed Core tools (ask_compliance, ask_support, open_ticket, check_request, list_approvals, decide, explain_request, audit_verify, list_users) to ask two governed AI demo apps under role-based access, human review and a hash-chained audit. Use when the user asks a bank policy or IT support question through Governed Core, wants to approve a held item, or wants to see the path a request took.
always: false
triggers: governed core, compliance assistant, support copilot, ask_compliance, ask_support, explain request, audit verify, approve as diego, approve as lucia
---

# Governed Core tools

Two demo apps run behind these tools. Every call goes through the app's own routes, so the
rules are exactly the ones a person on the web page gets. Nothing is answered from memory.

## Demo people

| App | User | Role | Can |
|---|---|---|---|
| compliance | `ana` | operations | Ask |
| compliance | `bruno` | finance | Ask; cannot read AML files |
| compliance | `gina` | compliance | Ask; reads AML files |
| compliance | `diego`, `elena` | compliance_officer | Approve held answers (Diego first, Elena backup) |
| support | `ana`, `pablo` | employee | Chat, open own tickets |
| support | `sofia` | support_agent | Also reads support runbooks |
| support | `lucia`, `marco` | support_lead | Approve access and account changes |
| support | `ivan` | it_admin | Reads admin runbooks |

## Flows

1. **Cited answer:** `ask_compliance(user="ana", question="How many hours do I have to report a suspected breach?")` returns status `answered` with `data.sources`.
2. **Hidden file:** `ask_compliance(user="bruno", question="What are the AML transaction monitoring thresholds?")` returns `abstained`. The file exists; Bruno's role may not read it, and the reply never says so.
3. **Held answer:** a regulatory question returns `waiting_review`. Then `list_approvals(app="compliance", approver="diego")` and `decide(app="compliance", approver="diego", ticket_id=..., action="approve")`. `check_request(app="compliance", user="ana", request_id=...)` now shows the answer.
4. **Support thread:** `ask_support(user="ana", message="My VPN keeps disconnecting")`, then `ask_support(..., message="It still fails", thread_id=<from the first reply>)` gives a ticket draft; `open_ticket(user="ana", thread_id=..., draft_id=...)` opens it.
5. **Held action:** `ask_support(user="ana", message="Give me admin access on the production database")` returns `waiting_review`; `decide(app="support", approver="lucia", ...)` runs `grant_access` once, as Lucia. `decide` as `ana` is refused (403).
6. **Path and proof:** `explain_request(app=..., user=..., request_id=...)` lists the stages (input checks, budget, cache, search, workflow, model, tools, review, output checks, audit). `audit_verify(app=...)` checks the hash chain.

## Rules when reporting

- Quote the tool's text and sources. If `isError` is true, report the message (for example `403: your role cannot do this`).
- `waiting_review` means a person must decide first. Say so; do not guess the answer.
- All companies, people and documents are invented.
