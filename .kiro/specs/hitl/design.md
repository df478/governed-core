# Human review plugin (`hitl`): Design

## The life of one hold

```
step sets needs_approval          tool with side_effect is called
         \                               /
          core: build snapshot, call hitl.open(...)  --fails--> Blocked("hold_failed")
                          |
                    Pending(ticket_id)  -> requester sees "waiting_review"
                          |
   open --(due)--> escalated --(due)--> overdue          sweep() moves it, never answers
     \                 |                  /
      +------ decide(approver, approve | correct | reject) ------+
                          |
              Governed.resume(snapshot, decision)
                          |
        Answer | Blocked("rejected: ...") | another Pending (chain, max_holds)
                          |
               queue.attach_result(ticket_id, result)
```

## Layout

```
plugins/hitl/
  __init__.py    ReviewQueue facade, build_hitl(config), review() helper
  types.py       Ticket, Event, TicketState, errors
  config.py      HitlConfig, Route, validation
  store.py       TicketStore protocol, MemoryTicketStore, SqliteTicketStore
  queue.py       open, decide, sweep, list_for, get_status, attach_result
tests/hitl/
```

## Core changes (small, reviewed)

| # | Change | Where |
|---|---|---|
| H1 | `Pending` gets `ticket_id: str | None` and `snapshot: dict` | `core/types.py` |
| H2 | `Decision(action, approver, text, reason, ticket_id, at)` | `core/types.py` |
| H3 | `Result` to and from dict (`result_to_dict`, `result_from_dict`) | `core/types.py` |
| H4 | `Governed._run` split: prepare, then `_continue(state, start_index, grants)`. `handle` and `resume` both call it. | `core/app.py` |
| H5 | `Governed.resume(snapshot, decision)` | `core/app.py` |
| H6 | `Grant(tool, args_hash)`: in `StepContext.tool`, a matching grant runs the tool once, then is used up. Tools that declare `approved_by` get it. | `core/workflow.py` |
| H7 | `RunOutcome` for a pause carries `kind` (`step` or `tool`), step name, tool name and args | `core/workflow.py` |
| H8 | Audit records: `resumes`, `human`, and `approved_by` in `tools` | `core/app.py` |
| H9 | After `Pending`, core calls `pack.services["hitl"].open(...)` if present | `core/app.py` |

The core knows only a tiny protocol (`open(...) -> ticket_id`). It never imports the plugin.

## Types

```python
@dataclass(frozen=True)
class Decision: action: str; approver: str; ticket_id: str; at: float; text: str | None = None; reason: str | None = None

class TicketState(str, Enum): OPEN; ESCALATED; OVERDUE; DECIDED

@dataclass
class Ticket:
    id: str; request_id: str; requester: str; requester_role: str
    kind: str                  # "step" | "tool"
    reason: str                # e.g. "conflict:kyc-refresh", "tool:create_exception_request"
    view: dict                 # shown to reviewers
    snapshot: dict             # private; only resume reads it
    approvers: tuple[str, ...]; backups: tuple[str, ...]
    state: TicketState; created_at: float; due_at: float; backup_due_at: float
    decision: Decision | None; result: dict | None
    history: list[Event]; version: int
```

## Snapshot (JSON, version 1)

```json
{
  "v": 1, "pack": "compliance",
  "request": {"user": "ana", "role": "operations", "text": "...(redacted)", "risk": "low", "critical": false},
  "request_id": "...", "risk_now": "high", "holds": 1,
  "state": {"data": {}, "output": null},
  "pause": {"kind": "step", "step": "decide", "next_index": 7, "tool": null, "args": null}
}
```

`state.data` must be JSON-safe. A step that stores something else fails closed (R1.4).

## Resume, exactly

```
resume(snapshot, decision):
  check version, pack name, step name exists            else Blocked("stale_snapshot")
  holds + 1 > max_holds                                  -> Blocked("too_many_holds")
  new request id; audit record gets resumes + human
  reject                                                 -> Blocked("rejected: reason"), done
  budget check for requester (no rate limit)             -> BudgetExhausted
  kind == step:
      approve  -> needs_approval cleared; output = output or data["draft"]; continue at next_index
      correct  -> output = text; data["human_corrected"] = True; continue at next_index
  kind == tool:
      approve  -> grants = [Grant(tool, hash(args))]; re-run the step at its own index
  _continue(...) -> output guardrails -> audit -> Result
```

`hash(args)` is SHA-256 of canonical JSON of the arguments. A grant is used up on first match.

## Sweep, exactly

```
for each ticket not DECIDED, oldest first:
  loop:
    if OPEN and now >= due_at:
        if backups: ESCALATED, event(at=due_at); backup_due_at = due_at + backup_sla
        else:       OVERDUE,   event(at=due_at)
    elif ESCALATED and now >= backup_due_at:
        OVERDUE, event(at=backup_due_at)
    else: break
```

Event times are the deadlines, not the sweep time. That is why the history does not depend on sweep timing (R3.5).

## Who may decide

```
can_decide(user, ticket) =
    user != ticket.requester
    and ( user in ticket.approvers
          or (ticket.state in {ESCALATED, OVERDUE} and user in ticket.backups) )
```

## Store

```python
class TicketStore(Protocol):
    def insert(self, t: Ticket) -> None
    def get(self, ticket_id: str) -> Ticket | None
    def find_by_request(self, request_id: str) -> Ticket | None
    def update(self, t: Ticket, expected_version: int) -> None   # raises Conflict if version differs
    def list(self, states: set[TicketState] | None) -> list[Ticket]
```

`decide` reads, checks, and calls `update(..., expected_version)`. If two people decide at once, one update loses with `Conflict`, which becomes `AlreadyDecided`. SQLite does this with `UPDATE ... WHERE version = ?`. The memory store uses a lock.

## Config

```yaml
hitl:
  store: memory                 # or sqlite:audit/tickets.db
  sla_hours: 4
  backup_sla_hours: 4
  approvers: [diego]
  backups: [elena]
  max_holds: 3
  routes:
    tool: { approvers: [diego], backups: [elena], sla_hours: 1 }
```

## Decisions

| Choice | Why | Cost |
|---|---|---|
| Snapshot and resume, not a long-lived paused process | Survives restarts, easy to test | Steps must keep state in `state.data` (JSON) |
| Tool approval re-runs the step with a grant | Steps stay plain functions, no generators | A step must be safe to run again from its start |
| Grant tied to exact arguments | A person approves one concrete action | A changed argument needs a new approval |
| Event times are deadlines | History is the same however often you sweep | Slightly late "at" for the notice |
| Sweep never decides | Required: no silent answers on regulated topics | A ticket can stay overdue forever (shown in red by the app) |
| Self-approval blocked | Basic separation of duties | Single-person demos need two users |
| Fail closed on hold errors | A broken queue must not leak a draft | User sees an error instead |
| `view` set by the step | The plugin stays domain-free | Each app builds its own view |

## Properties to test (Hypothesis)

| Part | Property |
|---|---|
| sweep | For any creation time, SLAs, and any list of sweep times, the history is the same sequence of states with the same event times. |
| sweep | A sweep never changes a decided ticket, and never creates a decision. |
| sweep | Running a sweep twice at the same time gives no new events. |
| decide | For any two decisions on one ticket, exactly one succeeds. |
| decide | The requester can never decide. A user not in the lists can never decide. |
| grant | A side-effect tool runs 0 times without approval and exactly 1 time with it. A call with other arguments pauses again. |
| resume | `reject` never runs any step or tool. |
| resume | A held draft is never returned before a decision. |
| resume | `Pending` then `resume(approve)` equals the result of the run with no hold, apart from audit fields. |
| snapshot | Any JSON-safe state survives save and resume unchanged. Non-JSON state fails closed. |
| audit | After any mix of holds, sweeps and resumes, `verify()` is ok. |
| chain | After `max_holds` holds the next hold returns `too_many_holds`. |

## Changes made while building (the code is the truth where it differs above)

| Spec said | Built | Why |
|---|---|---|
| `max_holds` checked at resume | Checked when the next hold is created (`holds + 1 > max_holds` gives `Blocked("too_many_holds")`) | The run stops before a useless ticket is made. |
| `hitl.open(...)` takes `holds` | Core keeps the count inside the snapshot | One place owns it. |
| Event writer in the plugin | `ReviewQueue.set_event_sink`; `Governed.__init__` adds its audit writer and shares its clock with the queue | The core owns the audit log. |
| `Pending.state` was the whole state | `Pending.state` hides `draft` and `review_view` | The requester must not see a held draft (test: `test_held_draft_is_not_returned_to_the_requester`). |
| `NeedsApproval.args` | `NeedsApproval.call_args` | Found by a test: `BaseException.args` turned the tool arguments into a tuple of key names, so the grant never matched. |
| `get_status` for the original request only | Same, and it follows `find_by_request` (latest ticket for that request id) | A resumed run gets a new request id and a new ticket. The stored result tells the caller where to look next. |

Known limits: if the process dies after a tool ran but before `attach_result`, the ticket stays decided with no result (the queue never runs the tool a second time, but nothing finishes the run either). A snapshot holds the redacted question text, so the ticket store should be protected like the audit log.
