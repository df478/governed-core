---
inclusion: fileMatch
fileMatchPattern: "plugins/hitl/**"
---
# Human review plugin rules

- **A sweep never decides.** It only moves a ticket open -> escalated -> overdue. Overdue tickets stay open for a human.
- **Fail closed.** If a hold cannot be saved (queue error, state not JSON-safe), return `Blocked("hold_failed")`. Never return the draft.
- **The requester never sees the draft or the snapshot** before a decision. `Pending.state` hides `draft` and `review_view`. Lists and status calls never return `snapshot`.
- **Event times are deadlines**, not the time a sweep ran, so history does not depend on sweep timing.
- **One decision per ticket.** Updates are compare-and-swap on `version`. A lost race becomes `AlreadyDecided`.
- **Separation of duties.** The requester can never decide their own ticket.
- A tool approval is a one-time `Grant` for exact arguments. Steps that call side-effect tools must be safe to run again from their start.
- Never name an exception attribute `args` (it shadows `BaseException.args` and turns a dict into a tuple of keys).
- No domain words in `plugins/hitl/`.
