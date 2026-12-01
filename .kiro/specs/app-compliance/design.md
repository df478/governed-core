# App 1, Compliance Assistant: Design

## Where it lives

```
governed-core/              (git root)
  core/  plugins/rag/       shared template, unchanged except R9
  plugins/hitl/             human review plugin (own spec, needed first)
  app-compliance/           <- this app: a separate, self-contained folder
    README.md  pyproject.toml  Dockerfile
    pack/
      config.yaml  steps.py  classify.py  tools.py
      prompts/    answer.v2.md  verify.v1.md  abstain.v1.md  escalate.v1.md
      docs/       synthetic corpus (about 10 files)
    app/
      server.py   FastAPI routes
      demo_users.py   mock sign-in
      ops.py      numbers from the audit log
      static/     index.html, app.js, style.css  (no build step)
    evals/        golden.yaml  run_evals.py
    scripts/      cost_estimate.py
    tests/        test_scenarios.py  test_api.py  test_evals.py  test_cost.py
  app-support/              app 2 (separate folder, own spec)
```

`app-compliance/pyproject.toml` depends on the core installed from the repo root (`pip install -e ..`), plus `fastapi` and `uvicorn`. The core stays free of web dependencies.

## The workflow (one request)

```
guardrails(in) -> budget
  -> classify -> retrieve -+-> [no evidence] -> abstain (+ review task) -> END
                           |
                           +-> assess_conflict -> generate -> verify -+-> ok -> decide -> answer | hold
                                                                       |
                                                                       +-> fail (1st) -> retrieve wider (goto)
                                                                       +-> fail (2nd) -> hold "uncited"
```

Steps (all in `pack/steps.py`; the model is called only in `generate`, and the optional `verify` judge):

| Step | Does | Tools allowed | Can hold? |
|---|---|---|---|
| `classify` | Rules set triggers and risk. `ctx.raise_risk`. | none | no |
| `retrieve` | `rag.search(role)`. On `NoEvidence` go to `abstain`. | none | no |
| `assess_conflict` | Reads `Evidence.conflict`. Raises risk to at least `medium`. Builds the side-by-side note. | none | yes (R4.2) |
| `generate` | `ctx.llm("answer.v2", ...)`. | none | no |
| `verify` | `verify_citations`. Retry via `goto: retrieve` once (`state.data["attempt"]`). | none | yes (R5.3) |
| `propose_action` | Only if trigger `action_request`. Calls `create_exception_request` (side effect). | `create_exception_request` | yes (pauses) |
| `decide` | High risk or any hold reason leads to `needs_approval`. Else writes `state.data["result"]`. | none | yes |
| `abstain` | `ctx.render("abstain.v1")`, calls `open_doc_review`. | `open_doc_review` | no |

`state.data["result"]` is the public payload the page shows:
`{status, risk, triggers, sources[], conflict?, draft?, note, review_task_id?}`. `Answer.data` carries it (R9.2).

## Risk rules (`classify.py`)

Plain keyword and pattern lists in code, covered by tests. No model call.

| Trigger | Examples of what matches (English and Spanish) |
|---|---|
| `regulatory` | regulator, sanction, fine, penalty, report to the authority, AML, reportar, multa, sanción |
| `financial` | amount, limit, transfer, fee, payment, límite, monto, comisión |
| `exception_request` | exception, waive, override, "can I skip", excepción, "puedo omitir" |
| `action_request` | open, create, submit, release, approve (as an order), "abre", "crea", "aprueba" |

Risk: `high` if `regulatory` or `action_request`; `medium` if `financial` or `exception_request`; else `low`. The Fake and extractive providers make this fully testable.

## Models and routing (`config.yaml`)

```yaml
approved_models: [claude-haiku, claude-sonnet]
routing:   { low: claude-haiku, medium: claude-sonnet, high: claude-sonnet }
fallback:  [claude-haiku]
prices:    { claude-haiku: {in: 1.0, out: 5.0}, claude-sonnet: {in: 3.0, out: 15.0} }   # USD per 1M tokens, from the brief
budget:    { monthly_usd: 2000, per_user_usd: 4, rate_per_min: 20, saver_threshold: 0.8 }
providers:
  claude-haiku:  { type: plugins.rag.extractive.ExtractiveProvider }        # demo default, no keys
  claude-sonnet: { type: plugins.rag.extractive.ExtractiveProvider }
  # real models, one line each:
  # claude-haiku:  { type: bedrock, model_id: <your approved Bedrock model id>, region: <region> }
rag: { docs: docs/, store: memory, top_k: 4, levels: {...}, access_levels: {...} }
hitl: { sla_hours: 4, approvers: [diego], backups: [elena] }
```

The names are the brief's models, but the shipped providers are the extractive stand-in. The README says so. `GPT-4o` and `GPT-4o mini` are left out on purpose: the brief says data may not leave approved AWS or on-prem, so they are allowed only after formal approval (ADR section 8).

## Roles and levels

| Role | Level | Reads |
|---|---|---|
| operations, finance, customer_service | 1 | `internal` documents listed for them |
| compliance, compliance_officer | 2 | plus `restricted` |
| legal | 3 | plus `confidential` |

`access_levels: public 0, internal 1, restricted 2, confidential 3`.

## The synthetic corpus (`pack/docs/`)

| File | doc_id | Version | Level | Roles | Role in tests |
|---|---|---|---|---|---|
| Compliance policy v3.2 | POL-CUMPL-001 | 3.2 current | internal | all staff roles | scenario 1 |
| Compliance policy v3.1 | POL-CUMPL-001 | 3.1 old | internal | all staff roles | old version hidden |
| KYC procedure | PROC-KYC-002 | 1 current | internal | operations, compliance | topic `kyc-refresh`: refresh every **2** years |
| KYC policy | POL-KYC-007 | 1 current | internal | operations, compliance | topic `kyc-refresh`: every **3** years (scenario 2) |
| Gift and hospitality | POL-GIFT-003 | 1 current | internal | all staff roles | factual question |
| Data retention | REG-DATA-010 | 1 current | internal | all staff roles | factual question |
| AML monitoring thresholds | POL-AML-004 | 1 current | restricted | compliance, compliance_officer | access test, regulatory risk |
| Expired complaints process | PROC-CLAIM-009 | 1 **old** | internal | customer_service | scenario 5 (stale, no current one) |
| HR disciplinary notes | HR-LEGAL-050 | 1 current | confidential | legal | leakage test |

Each file starts with the RAG front matter. All text is invented and short (a few paragraphs).

## Human review (what the app needs from `plugins/hitl`)

```python
queue.enqueue(request_id, pending, requester, approvers, backups, sla_s, now) -> Ticket
queue.decide(ticket_id, approver, action, text=None, reason=None, now) -> Decision   # approve | correct | reject
queue.sweep(now) -> list[Event]        # moves to backup, then marks overdue
queue.list(for_user) / queue.get(ticket_id)
Governed.resume(request_id, decision) -> Result      # continues after approve/correct, or ends on reject
```

Rules the app relies on: a ticket always has an approver, a backup, and a due time; `sweep` never answers on its own; every state change returns an event that goes to the audit log. The server calls `sweep` on a timer and on `POST /api/admin/sweep` (demo). Time is injected so tests can move it.

## API

| Route | Who | Returns |
|---|---|---|
| `POST /api/ask` | any user | `{request_id, status, text, data}` |
| `GET /api/requests/{id}` | the requester | current status, final text when ready |
| `GET /api/approvals` | compliance_officer | open tickets (due time, backup flag, overdue flag) |
| `POST /api/approvals/{id}/decision` | compliance_officer | the resumed result |
| `GET /api/audit?limit=` | compliance_officer, legal | latest records |
| `GET /api/audit/verify` | same | hash chain result |
| `GET /api/ops/summary` | compliance_officer, legal | numbers from the audit log |
| `POST /api/admin/sweep` and `POST /api/admin/demo/spend` | only when `DEMO_MODE=1` | run SLA sweep; set spend to show saver mode |
| `GET /health` | open | `{ok, mode}` |

Demo user is sent as header `X-Demo-User`. Unknown user gives 401. Wrong role gives 403.

## The page

One static page, no build step, plain JS. Four tabs.

| Tab | Shows |
|---|---|
| Ask | User switcher with a "mock sign-in" label. Question box. Answer card: status chip, risk badge, "saver mode" badge, answer text, sources with quoted evidence, conflict side by side, review status line. |
| Approvals | Only for the approver. List with due time. Detail with draft, sources, risk. Buttons: approve, correct, reject. |
| Ops | Cards: queries, tokens, cost vs monthly cap, escalations, abstentions, blocks, overdue. Simple bars. |
| Audit | Table of records, "verify chain" button with green or red result. |

Design rules: light and dark theme from system, large text, visible focus, status never shown by color alone (icon and word), works at phone width.

## Decisions

| Choice | Why | Cost |
|---|---|---|
| Extractive provider as default | Runs with no keys, answers are real quotes, passes citation checks, judges can try it | Answers read as excerpts, not prose. Page says so. |
| Rule classifier, not a model | Testable, free, no leak risk | Misses odd phrasing. Golden set tracks misses. |
| Hold on conflict only for medium or high | Matches the brief (escalate when regulatory) | Low-risk conflicts are shown, not held |
| Retry once with wider search, then hold | Fixes most citation gaps cheaply | One extra model call (cost counted) |
| App folder outside `core/` | Contest needs two separate app folders; proves the core is reusable | Install step needs `pip install -e ..` |
| Ops from audit log | One source of truth, nothing extra to keep in sync | Reads the file each time (fine for a demo) |
| Mock sign-in | Honest about scope | Not secure. Labelled in UI and README. |

## Properties and checks to test

| Area | Test |
|---|---|
| Access | For every role and every golden question, no unreadable `doc_id` appears in text, sources, ticket, or audit. |
| Risk | Risk only rises in a run. `high` triggers always end in a held ticket. |
| Hold | An unverified draft never appears in a requester response. |
| SLA | For any start time and sweep times, a ticket is with the approver, then the backup, then `overdue`, in that order, and never answered by a sweep. |
| Abstain | A question with no readable evidence never calls a model (model call count 0 in audit). |
| Tools | `create_exception_request` never runs before approval; runs exactly once after. |
| Cost | `cost_estimate.py` equals the ADR numbers within one cent. |
| API | Wrong role gives 403 for every protected route. A requester cannot read another user's request. |

## Changes made while building (the code is the truth where it differs above)

| Spec said | Built | Why |
|---|---|---|
| Folder `app/`, `classify.py` in `pack/` | `compliance_app/` (code and page), `pack/` holds only config, steps, tools, prompts, docs | Two apps will sit side by side. Package names must differ. A pack file cannot import a sibling file. |
| Prompts: answer, verify, abstain, escalate | `answer.v2`, `abstain.v1`, `conflict.v1` | No judge model, so no verify prompt. The "waiting for review" text is fixed in `server.py`. |
| Sweep on a timer | Sweep on every read of tickets or status, plus demo routes `sweep` and `advance` | No background thread to manage, and tests stay exact. |
| Only a step list in config | Core goto `END` and `max_steps: 14` | A step that holds a draft must stop the flow. A wider retry runs the middle steps twice. |
| `Pending.state` is the run state | Only `state.data["public"]` is returned | Held evidence and drafts must not reach the requester. |
| Tool hold shows nothing | Tool name and arguments are added to the reviewer's view | An approver must see exactly which call they approve. |
| Retrieval on chunk text | Title is matched and embedded too; pack sets `min_coverage: 0.4`; more filler words | "AML thresholds" lives in the title. One shared word ("policy") must not count as evidence. |
| Budget check on every resume | Only on `approve`. A person's own text (`correct`) costs nothing | A request held for budget reasons has to be answerable by hand. |
| `decision` is always `answered` | A step may set `audit_decision` (the app uses `abstained`) | The ops view counts abstentions from the audit log. |
| Conflict held only for medium or high | A conflict raises risk to medium, so it is always held | Simpler and safer. |

Not done: a person checking the page in a browser (8.4), and a public deploy (10.2).
