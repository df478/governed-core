# App 2, Internal Support Copilot: Design

## Layout

```
app-support/
  pyproject.toml          support-app (fastapi, uvicorn, pydantic); depends on governed-core
  Dockerfile
  README.md
  support_app/
    __main__.py           python -m support_app --demo
    server.py             FastAPI routes (R8)
    classify.py           intent, category, priority, risk (R2)
    threads.py            ThreadStore: per-user threads, last 6 turns, redacted (R1)
    tickets.py            TicketDraft schema (pydantic), rule-based draft, ticket store (R4)
    llm_choice.py         same switches as app 1 (COMPLIANCE_LLM -> SUPPORT_LLM, etc.)
    demo_users.py
    ops.py                numbers from the audit log
    static/               index.html, style.css (copied from app 1), app.js (own screens)
  pack/
    config.yaml
    steps.py
    tools.py              create_ticket, grant_access, reset_account (local JSON files)
    prompts/              steps.v1, standalone.v1, ticket.v1, no_evidence.v1, multiquery.v1
    docs/                 10 invented procedures (below)
  evals/
    golden.yaml           at least 15 cases
    run_evals.py          rule-based gates (R9.2)
    judge_evals.py        thin runner over plugins/evals/judge.py (R11)
  tests/
```

Domain words (VPN, ticket, CRM) live only here, as in app 1. Steering: `.kiro/steering/app-support.md`.

## Request path

```
POST /api/chat {thread_id?, text}
  -> ThreadStore: create or load (owner check), redact, keep last 6 turns
  -> Governed.handle(Request(user, role, text, meta={thread_id, intent?}))
       guardrails(text only) -> workflow:
       classify -> open_ticket? -> cache_lookup -> rewrite -> retrieve -> generate_steps
                -> verify -> propose_action -> draft_ticket -> decide | no_evidence
  -> ThreadStore.append(user turn, assistant turn summary)
  -> present(result)
```

Steps read the earlier turns from the `threads` service (`ctx.service("threads")`) by
`meta["thread_id"]`. The thread text never becomes the request input, so guardrails and the
audit `input` field see only the new message (R1.5).

## Workflow steps (`pack/steps.py`)

| Step | Does | Jumps |
|---|---|---|
| `classify` | Sets `intent`, `category`, `priority`, triggers; `raise_risk` | - |
| `open_ticket` | Only when `meta.intent == "open_ticket"`: reads the confirmed draft from `threads`, calls `create_ticket`, sets the result | `END` |
| `cache_lookup` | Only `how_to`, no thread history, low risk (R7.2) | `END` on hit |
| `rewrite` | Search text. Demo: last user turn + new text. Live: `standalone.v1`, then multi-query rewrites | - |
| `retrieve` | `rag.search_many(...)`; `P1` skips to `draft_ticket` | `no_evidence`, `draft_ticket` |
| `generate_steps` | `steps.v1`: numbered steps, each with `[S#]` | - |
| `verify` | Citation check, one wider retry, then hold `uncited` | `retrieve` once |
| `propose_action` | `access_request` -> `grant_access(user, system, level)`; `account_action` -> `reset_account(target)`. Side effect: pauses for the lead | - |
| `draft_ticket` | For `still_broken`, `outage`, after no evidence: `ticket.v1` (live) or rules (demo); schema check; redact | - |
| `decide` | Compose steps + draft; store safe answers in the cache | `END` |
| `no_evidence` | Fixed message (`no_evidence.v1`, render only) + ticket draft offer | `END` |

`workflow.max_steps: 16` (the citation retry runs the middle steps twice).

## Ticket schema (`tickets.py`)

```python
class TicketDraft(BaseModel):
    title: constr(min_length=5, max_length=90)
    category: Literal["network", "access", "hardware", "software", "account", "other"]
    priority: Literal["P1", "P2", "P3", "P4"]
    summary: constr(min_length=10, max_length=800)
    steps_tried: list[constr(max_length=160)] = []   # from the thread's earlier step cards
    affected_system: constr(max_length=60) = "unknown"
```

Live model JSON goes through `parse_json` (shared with the judge, R11) then `TicketDraft.model_validate`.
The classifier's priority wins when the model's priority is lower for an outage (an outage is
never downgraded by a model). The draft is kept in the thread under a `draft_id`; confirm sends only
the `draft_id` and optional edited title and summary (redacted again).

## Classifier rules (`classify.py`)

| Intent | Words (EN / ES, examples) |
|---|---|
| `outage` | down, outage, everyone, all users, nobody can / caído, nadie puede, todos |
| `still_broken` | still, didn't work, same error, again / sigue, no funcionó, otra vez |
| `access_request` | give me access, permission, admin rights, add me to / dame acceso, permisos |
| `account_action` | reset (someone's) password, unlock, disable account, delete user / restablecer, desbloquear, borrar usuario |
| `how_to` | how do I, how to, where, can I / cómo, dónde, puedo |

Priority: `P1` if `outage`, or "production" with "down"; `P2` if "blocked", "can't work", "no puedo trabajar"; `P4` if a question with no problem words; else `P3`.
Risk: `high` if `access_request`, `account_action`, or the words production / prod / admin / root / delete; `medium` if `outage`; else `low`.
"Another person's account" (R6.2): an `account_action` whose target is not the requester ("the CEO", a name, an email) stays high and adds trigger `third_party`.

## Thread store (`threads.py`)

In memory, `dict[thread_id] -> Thread(owner, turns: deque(maxlen=6), drafts: dict)`. `thread_id` is
`uuid4().hex`. Every turn is redacted with `core.guardrails.redact_pii` before storing. `get(thread_id, user)`
raises `NotFound` for both "missing" and "not yours". Registered as pack service `threads` by the
server (not by `load_pack`), so tests can give their own.

## Core change C1 (`core/types.py`, `core/app.py`)

```python
@dataclass(frozen=True)
class Request:
    ...
    meta: Mapping[str, str] = field(default_factory=dict)
```

- Validated in `Governed.handle`: keys match `[a-z_]{1,32}`, values are `str` of at most 64 characters, at most 8 keys. Otherwise the request is `Blocked("bad_meta")`, audited, before guardrails.
- Written to the audit record as `meta`.
- Saved in the snapshot of a held run and restored by `resume` (`result_to_dict` / snapshot version stays 1, missing `meta` reads as `{}`).
- Tests: property test that meta round-trips through hold and resume; bad meta is blocked and audited; every existing test stays green.

## Corpus (`pack/docs/`, all invented)

| doc_id | Title | Level | Roles |
|---|---|---|---|
| PROC-VPN-001 | Fix VPN disconnects | internal | all |
| PROC-PWD-002 | Reset your own password | internal | all |
| PROC-MFA-003 | Set up MFA on a new phone | internal | all |
| PROC-LAP-004 | Request a new laptop | internal | all |
| PROC-PRN-005 | Printer will not print | internal | all |
| PROC-ACC-006 | Request access to a business system | internal | all |
| POL-SW-007 | Allowed software list | internal | all |
| RUN-CRM-008 | CRM outage runbook | restricted | support_agent, support_lead, it_admin |
| RUN-DB-009 | Production database access (break-glass) | confidential | it_admin |
| PROC-PHI-010 | Report a phishing email | internal | all |

`topic` tags for conflict detection: two versions of PROC-PWD-002 (v1 old: 90-day rotation; v2 current: no forced rotation) to show the "current version only" rule.

## Config sketch (`pack/config.yaml`)

```yaml
name: support
approved_models: [claude-haiku, claude-sonnet]
routing: { low: claude-haiku, medium: claude-sonnet, high: claude-sonnet }
providers: { claude-haiku: { type: plugins.rag.extractive.ExtractiveProvider }, ... }
budget: { monthly_usd: 1000, per_user_usd: 2, rate_per_min: 30, saver_threshold: 0.8 }
guardrails: { input: [injection, pii, max_length], output: [pii], max_length: 2000 }
tools:
  create_ticket:  { fn: tools.create_ticket,  side_effect: false }
  grant_access:   { fn: tools.grant_access,   side_effect: true }
  reset_account:  { fn: tools.reset_account,  side_effect: true }
rag: { docs: docs/, embedder: hash, top_k: 4, min_coverage: 0.4, levels: {...}, access_levels: {...} }
cache: { threshold: 0.95, ttl_hours: 24, embedder: rag }
hitl:
  sla_hours: 2
  backup_sla_hours: 2
  approvers: [lucia]          # support lead
  backups: [marco]            # backup lead
  routes: { tool: { approvers: [lucia], backups: [marco], sla_hours: 2 } }
workflow: { max_steps: 16, steps: [...] }
```

Demo users: `ana` employee, `pablo` employee, `sofia` support_agent, `lucia` support_lead, `marco` support_lead, `ivan` it_admin.

## API (`server.py`)

| Route | Who |
|---|---|
| `POST /api/chat` `{thread_id?, text}` | any user |
| `GET /api/threads/{id}` | owner only (404 otherwise) |
| `POST /api/tickets/confirm` `{thread_id, draft_id, title?, summary?}` | owner only |
| `GET /api/my-tickets` | any user |
| `GET /api/queue` | support_agent and up |
| `GET /api/approvals`, `POST /api/approvals/{id}/decision` | support_lead |
| `GET /api/audit`, `GET /api/audit/verify`, `GET /api/ops/summary` | support_lead, it_admin |
| `GET /health` | anyone |

## Page

Same sidebar, people panel and card styles as app 1 (`style.css` copied, not shared, because the
contest wants two separate folders). Screens:

- **Chat**: message list; assistant turns show a **steps card** (numbered steps, source chips), or a
  **ticket draft card** (fields, editable title and summary, "Open ticket" button), or a status card
  (waiting for the lead, blocked, no evidence). "New conversation" button. Scenario cards below.
- **My tickets**: own tickets, priority chip, age.
- **Queue** (agent and up): all tickets, P1 first; P1 older than 1 hour in red.
- **Approvals** (lead): the exact tool and arguments, requester, procedure, approve / reject.
- **Ops** and **Audit**: as app 1.

## Tests

| File | Covers |
|---|---|
| `tests/test_core_request_meta.py` (core) | C1: validation, audit field, hold/resume round-trip (property) |
| `tests/test_support_classify.py` | Rules in EN and ES; property: risk is `high` whenever intent is an action |
| `tests/test_support_threads.py` | Owner check (404 for both), last 6 turns, redaction; property: no turn of user A is ever returned to user B |
| `tests/test_support_tickets.py` | Schema; rule draft always valid (property over random threads); invalid model JSON -> retry -> rule draft; outage never downgraded |
| `tests/test_support_scenarios.py` | The ten scenarios in R9 with a fake clock |
| `tests/test_support_api.py` | 403/404 matrix, confirm flow |
| `tests/test_support_evals.py` | Gates fail when broken on purpose (for example access filter off) |

## Decisions

- **Confirm is a governed request**, not a direct write, so every ticket has an audit record and the budget and rate limit apply.
- **Thread history is a service, not request text**, so guardrails and the audit see each message once.
- **No core change for tickets.** Tickets are app data; only the thread id needs `Request.meta`.
- **Rule-based ticket drafts in the demo**, so judges see the full flow with no key.
