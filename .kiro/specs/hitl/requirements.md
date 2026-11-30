# Human review plugin (`hitl`): Requirements

An optional plugin (`plugins/hitl/`) plus a small core change. It turns a paused run (`Pending`) into a ticket for a named person, with a deadline, a backup person, and a way to continue the run after the person decides. Both apps use it. The words "bank" and "compliance" never appear here.

A pack turns it on with a `hitl:` block in `config.yaml`.

## Scope rules

- The plugin never decides. It only holds, reminds, escalates and records.
- A held request fails **closed**: if it cannot be saved as a ticket, the user gets `Blocked("hold_failed")`, never the draft.
- Time is injected (a `clock`), so every deadline rule can be tested without waiting.
- Runs with no server: tickets live in memory or in a SQLite file.

## R1. Hold: a Pending becomes a ticket

1. WHEN a run pauses (a step sets `needs_approval`, or a tool with `side_effect: true` is called) AND the pack has `hitl` THEN the core SHALL open a ticket and return `Pending` with its `ticket_id`.
2. A ticket SHALL hold: ticket id, request id, requester (user, role), reason, `view` (what the reviewer sees), a private `snapshot` (what is needed to continue), approvers, backups, state, created time, due time, and history.
3. THE `view` SHALL come from `state.data["review_view"]` set by the step. THE `snapshot` SHALL never be returned by any list or get call meant for people. Only `resume` reads it.
4. IF the snapshot cannot be saved as JSON, or the queue fails, THEN the core SHALL return `Blocked("hold_failed")` and audit it.
5. The snapshot SHALL store the request text **after** input redaction.

## R2. Who reviews, and by when

1. Each ticket SHALL get approvers, backups and an SLA from config. A `routes` entry MAY override them by reason prefix (the part before `:`, for example `tool`, `conflict`).
2. IF a ticket has no approver THEN opening it SHALL fail (R1.4).
3. THE person who made the request SHALL NOT decide their own ticket (`self_approval` error).
4. Only a listed approver, or a backup once the ticket is escalated or overdue, MAY decide.

## R3. Deadlines and escalation

1. A new ticket SHALL be `open`, due at `created + sla`.
2. WHEN `sweep()` finds an `open` ticket past due THEN it SHALL move to `escalated` (assigned to the backups, due at `old due + backup_sla`). IF there are no backups THEN it SHALL go to `overdue`.
3. WHEN an `escalated` ticket is past due THEN it SHALL become `overdue`.
4. AN `overdue` ticket SHALL stay open for a decision. A sweep SHALL NEVER answer, approve or close a ticket.
5. THE steps and the time of each move SHALL not depend on how often `sweep()` runs. Running it late, or twice, gives the same history.
6. EVERY move SHALL emit an event (R7).

## R4. Decide

1. A decision SHALL be one of `approve`, `correct` (needs non-empty `text`), `reject` (needs a `reason`).
2. A ticket for a **tool** hold SHALL accept only `approve` and `reject`. A person cannot edit a tool call.
3. A ticket SHALL be decided **once**. A second decision SHALL fail with `AlreadyDecided`, even when two people act at the same moment.
4. A decision SHALL record the approver, action, text or reason, and time.

## R5. Resume (core)

1. `Governed.resume(snapshot, decision)` SHALL continue the paused run and return a `Result`.
2. `reject` SHALL end the run with `Blocked("rejected: <reason>")`. Nothing else SHALL run.
3. `approve` on a **step** hold SHALL clear the hold and continue with the next step. If the step left a `draft` and no output, the draft becomes the output.
4. `correct` SHALL use the reviewer's text as the output. It SHALL pass the output guardrails. It SHALL be marked `human_corrected` in the result data.
5. `approve` on a **tool** hold SHALL re-run the same step with a one-time grant for that tool and those exact arguments. The tool SHALL run **once**, as the approver. A different call, or a second call, SHALL pause again.
6. THE resume SHALL be checked against the budget for the original requester. It SHALL NOT count toward the rate limit.
7. IF the pack changed so the snapshot no longer fits (unknown step) THEN resume SHALL return `Blocked("stale_snapshot")`.
8. A request SHALL NOT be held more than `max_holds` times in a chain (default 3). After that: `Blocked("too_many_holds")`.

## R6. Audit

1. A resume SHALL write its own audit record with `resumes: <original request id>` and `human: {approver, action, ticket, at}`. The original record stays as it was written.
2. A tool run after approval SHALL appear in `tools` with `approved_by`.
3. Ticket events SHALL be written as audit records with an `event` field (not request records). The hash chain SHALL still verify.

## R7. Events

1. THE queue SHALL call `on_event(Event)` for: `created`, `escalated`, `overdue`, `decided`, `result_attached`.
2. An `Event` SHALL hold: event, ticket id, request id, time, actor, and details.
3. A failing `on_event` SHALL NOT stop the queue change. It SHALL be counted and reported by `queue.stats()`.

## R8. Reading tickets

1. `list_for(user)` SHALL return tickets that user may decide now (open, escalated or overdue), with `view` but without `snapshot`.
2. `get_status(request_id, user)` SHALL tell the requester the state (`waiting_review`, `escalated_to_backup`, `overdue`, `decided`) and, after a decision, the stored result. It SHALL refuse anyone but the requester and listed approvers.
3. After resume, the app SHALL call `attach_result(ticket_id, result)` so the requester can read the final outcome.

## R9. Config and startup

1. THE `hitl:` block SHALL accept: `store` (`memory`, `sqlite:<path>`, or `module.Factory`), `sla_hours`, `backup_sla_hours`, `approvers`, `backups`, `max_holds`, `routes`.
2. A bad value SHALL stop the pack at startup with the key name.
3. `approvers` SHALL NOT be empty unless every route gives its own.

## Out of scope

Email or chat notifications (use `on_event`), approver calendars or rotas, multi-step approval chains, a web page (each app builds its own).
