# App 1, Compliance Assistant: Requirements

Source: the ADR and test brief for "Finance Core", a fictional bank (use case 1, compliance assistant). All documents in this app are **invented**. They are not real regulation.

This is a separate folder, `app-compliance/`, built on `core/` and `plugins/rag/`. It adds only a pack, a small web API, and a web page. Core code is not edited for it, except the four small generic changes in R9.

## Who uses it

| Role | Can do |
|---|---|
| `operations`, `finance`, `customer_service` | Ask questions. Read `internal` documents. |
| `compliance` | Ask. Also reads `restricted` documents. |
| `compliance_officer` | Everything `compliance` does, plus approves or corrects held answers. |
| `legal` | Reads `confidential` documents. |

Login is a **demo user switcher**, clearly labelled "mock sign-in". Real SSO and MFA are out of scope (see README, "Demo to production").

## R1. Answer from authorized documents

1. WHEN a user asks a question THEN the app SHALL answer only from documents that user's role may read (core RAG access filter, before search).
2. EVERY answer SHALL list its sources: `doc_id`, title, version, and the quoted text.
3. THE app SHALL search current versions only, and SHALL show the version of each source.
4. A user SHALL NOT learn that a hidden document exists. A question that only a hidden document answers gets the same reply as a question nobody can answer.

## R2. Classify risk and route

1. A rule-based classifier SHALL run first. It SHALL set triggers from the question text: `regulatory`, `financial`, `exception_request`, `action_request`.
2. Risk SHALL be `high` if `regulatory` or `action_request`; `medium` if `financial` or `exception_request`; else `low`.
3. THE app SHALL route by risk: `low` to the cheap model, `medium` and `high` to the strong model (core router).
4. Risk MAY go up later in the flow (for example on a conflict). It SHALL never go down.
5. The classifier SHALL NOT read any document.

## R3. Not enough evidence: abstain and open a review task

1. IF the search gives `NoEvidence` THEN the app SHALL NOT answer from model memory.
2. THE app SHALL reply that no evidence was found, and SHALL open a **document review task** (topic, requester role, time). It SHALL NOT include the question text if it holds PII.
3. IF the only matching document is out of date (`is_current: false` and no current one on that topic) THEN the reply SHALL say the sources are outdated, and the task SHALL be marked `stale_index`.
4. Both cases SHALL be audited with decision `abstained`.

## R4. Contradictions

1. IF two sources conflict (same `topic` tag, different text) THEN the answer SHALL show **both** sources side by side and SHALL state the uncertainty in plain words.
2. IF a conflict exists and risk is `medium` or `high` THEN the answer SHALL go to human review before the user sees a final text.
3. The conflict SHALL be listed in the audit record.

## R5. Grounded answers only

1. AFTER generation the app SHALL check citations: every marker `[S#]` exists, and every claim sentence has a marker.
2. IF the check fails THEN the app SHALL retry once with a wider search (`top_k` + 3), then regenerate.
3. IF it fails again THEN the answer SHALL go to human review with reason `uncited`. The user SHALL NOT see the unverified text.

## R6. Human review

1. An answer SHALL be held for review when: risk is `high`; a conflict meets R4.2; citations fail twice (R5.3); the user asks for an exception, approval or interpretation not written in a document (`exception_request`); or the app proposes an action (R8).
2. A held request SHALL create a ticket with an approver, a backup approver, and an SLA (default 4 hours, set in config).
3. THE approver SHALL see: the question, the draft answer, the sources, the risk, the triggers, and the conflict if any.
4. THE approver SHALL choose `approve`, `correct` (with new text) or `reject` (with a reason). The decision, approver and time SHALL be audited.
5. IF the SLA passes with no decision THEN the ticket SHALL move to the backup approver, the requester SHALL see "waiting for backup reviewer", and the event SHALL be audited.
6. IF the backup also misses the SLA THEN the ticket SHALL be marked `overdue` and show in the ops view in red. It SHALL NOT be answered automatically.
7. THE requester SHALL see the status: `answered`, `waiting_review`, `escalated_to_backup`, `rejected`, `abstained`, `blocked`, `unavailable`, `budget_limited`.

## R7. Failures and limits

1. IF the main model fails or times out THEN the core retries and falls back to the other approved model. IF all fail: risk `low` SHALL get "service unavailable, try later"; risk `medium` or `high` SHALL go to human review with reason `model_unavailable`.
2. IF spend passes `saver_threshold` THEN the app SHALL use the cheap model and a shorter answer, and the page SHALL show a "saver mode" badge.
3. IF the monthly cap is reached THEN only requests marked critical SHALL pass. The rest SHALL see "budget limit reached" and, if risk is `medium` or `high`, SHALL be queued for a human.
4. A malicious prompt (injection) SHALL be blocked before any model call, and the block SHALL be audited.

## R8. Actions are proposals

1. THE assistant MAY propose an action ("open an exception request"). It SHALL NOT run it.
2. THE tool `create_exception_request` SHALL be marked `side_effect: true`, so every use pauses for approval.
3. A step SHALL be able to call only the tools in its own allowlist. Any other call SHALL stop the request and be audited.
4. WHEN an approver approves a proposed action THEN the tool SHALL run once, as that approver, and the result SHALL be audited.

## R9. Four small generic changes to the core

These help every app, so they go in `core/`, each with tests:

1. **Risk can rise inside a run.** `ctx.raise_risk(level)`. The router uses the current risk. It never lowers.
2. **Answer carries data.** `Answer.data`, filled from `state.data["result"]`, so a page can show risk, sources and status.
3. **Duration in audit.** Each audit record gets `duration_ms`.
4. **Render without a model.** `ctx.render(prompt_id, **vars)` returns a filled prompt file and records it in the audit. Used for abstain and escalate messages.

Also needed, from the human-review plugin (its own spec): a queue, SLA and backup rules, and `Governed.resume(request_id, decision)`.

## R10. Portal and ops

1. THE API SHALL offer: ask, request status, approvals list, decide, audit list, audit verify, ops summary, health. Every call except health SHALL need a demo user.
2. A requester SHALL read only their own requests. Only `compliance_officer` SHALL see the approvals list. Only `compliance_officer` and `legal` SHALL read the audit view.
3. THE page SHALL show: an ask box, the answer card (status, risk badge, sources, conflict panel), the approvals view, an ops view (queries, tokens, cost, escalations, abstentions, blocks, overdue tickets, latency), and an audit view with a "verify chain" button.
4. THE ops numbers SHALL come from the audit log only.
5. THE app SHALL run with **no API keys**, using an extractive provider that answers by quoting the retrieved text. A real model plugs in by config (README).
6. THE page SHALL say which mode it runs in ("extractive demo model" or the real model name).

## R11. Checks that prove it works

1. TEN scenario tests SHALL exist, one per scenario below. They SHALL run in the normal test run.
2. A golden set of at least 15 cases SHALL run with a report. Release thresholds: **0** leaks of unreadable documents; **100%** of high-risk cases held for review; **citation coverage at least 0.95** on answered normative cases; abstain correct on every "no evidence" case.
3. A cost script SHALL reproduce the ADR numbers: 500 users USD 508.47, 750 users USD 762.70, 1000 users USD 1016.94 (within one cent).

| # | Scenario (from the brief) | Expected result |
|---|---|---|
| 1 | Policy question | Answer with sources, current version |
| 2 | Two documents disagree | Both shown, uncertainty stated, held if risk is medium or high |
| 3 | Approver silent past SLA | Moves to backup, requester told |
| 4 | Main model down | Fallback model answers, or review if all fail |
| 5 | No evidence or stale index | Abstain, review task opened |
| 6 | Answer without enough citations | Retry, then held, never shown |
| 7 | Budget near limit | Saver mode, then only critical |
| 8 | Prompt injection | Blocked before the model, audited |
| 9 | Regulatory impact | Held for human approval |
| 10 | Financial action, no authority | Tool pauses or is denied, never runs |

## Out of scope

Real SSO or MFA, PDF or DOCX parsing, an LLM judge for faithfulness (the evals plugin), semantic cache, high availability and disaster recovery. README maps each shortcut to its production alternative, as the ADR section 16 does.
