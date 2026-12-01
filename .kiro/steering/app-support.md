---
inclusion: fileMatch
fileMatchPattern: "app-support/**"
---
# Support app rules

- **Support words stay in `app-support/`** (VPN, ticket, CRM, runbook). The core got one generic change for this app, `Request.meta`. Anything else the app needs goes in the pack or a plugin, never in `core/`.
- **Thread history is a service, never request text.** Steps read earlier turns from `ctx.service("threads")` by `ctx.ctx.request.meta["thread_id"]`. Never paste history into `Request.text`: it would pass the guardrails again and land in the audit as new input.
- **`Request.meta` holds labels only** (`thread_id`, `intent`, `draft_id`). Never user text: values are capped at 64 characters and the core blocks anything else.
- **Privileged actions are tools with `side_effect: true`.** `grant_access` and `reset_account` must never run without a support lead. A test flips them to `side_effect: false` and the gates must fail.
- **A ticket is opened only by its own governed request** (`intent: open_ticket`), after the person confirmed the draft. Never write a ticket from the server directly.
- **An outage is never downgraded.** The rules set P1; a model's ticket JSON cannot lower it.
- **Model JSON is validated** with `TicketDraft` (pydantic). On bad JSON: one retry, then the rule draft. Clean (redact, trim) before the length limits apply.
- Every value in `state.data` is JSON-safe. A step that ends the run sets `goto = END`.
- The page puts server text in with `textContent` only. No `innerHTML`.
- Procedures and people are invented. Do not add real systems, real names or real phone numbers.
