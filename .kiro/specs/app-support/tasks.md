# App 2, Internal Support Copilot: Tasks

Each task ends with passing tests. App 1 and core tests stay green after every task.

- [x] 0. Core and shared code
  - [x] 0.1 C1 `Request.meta`: field, validation (`Blocked("bad_meta")`), audit field, snapshot and `resume` (R10)
  - [x] 0.2 Property test: meta survives hold and resume; existing tests green (`tests/test_core_request_meta.py`, 12 tests)
  - [x] 0.3 Move the judge's generic code to `plugins/evals/judge.py`; app 1's `judge_evals.py` becomes a thin runner; its tests green (R11)
- [x] 1. App skeleton
  - [x] 1.1 `app-support/` folder, `pyproject.toml`, README stub, `demo_users.py`
  - [x] 1.2 Corpus: 10 procedures from design.md (PROC-PWD-002 in two versions, so 11 files)
  - [x] 1.3 `pack/config.yaml` and prompts (`steps.v1`, `standalone.v1`, `ticket.v1`, `no_evidence.v1`, `multiquery.v1`)
- [x] 2. Classifier (`classify.py`): unit tests EN and ES; property: action intents are always high risk (R2)
- [x] 3. Threads (`threads.py`): owner check, 6 turns, redaction; property: no cross-user turn (R1)
- [x] 4. Tickets (`tickets.py`): schema, rule draft, model JSON with one retry, outage never downgraded; property: rule draft always valid (R4)
- [x] 5. Steps and tools
  - [x] 5.1 `steps.py`: classify, open_ticket, cache_lookup, rewrite, retrieve, generate_steps, verify, propose_action, draft_ticket, decide, no_evidence
  - [x] 5.2 `tools.py`: `create_ticket` (no side effect), `grant_access` and `reset_account` (side effect), writing to `SUPPORT_DATA_DIR`
- [x] 6. Ten scenario tests (R9.1), fake clock; plus the live-model path with a fake model (JSON draft, retry, standalone rewrite)
- [x] 7. API (R8.1): routes, role checks, 403/404 matrix, confirm flow
- [x] 8. Page (R8.2)
  - [x] 8.1 Copy the look from app 1; Chat screen with steps card and ticket draft card
  - [x] 8.2 My tickets, Queue, Approvals
  - [x] 8.3 Ops and Audit
  - [ ] 8.4 Check in a browser (NOT DONE: needs a person; `scripts/smoke_live.py` walks the flows over HTTP on a real server)
- [x] 9. Evals
  - [x] 9.1 `golden.yaml` (21 cases) and `run_evals.py` with the R9.2 gates
  - [x] 9.2 Tests that each gate fails when its rule is broken on purpose (access filter, tool approval, outage priority, citations)
  - [ ] 9.3 `judge_evals.py` over `plugins/evals/judge.py` is built and tested with a fake judge. A Groq run needs the user's key (NOT DONE)
- [x] 10. Ship
  - [x] 10.1 `Dockerfile`, `/health`, runs with no keys (the image was not built in this session)
  - [x] 10.2 README: run steps, demo script, "Demo to production" table
- [x] 11. Kiro setup
  - [x] 11.1 Steering `app-support.md` (support words stay in this folder)
  - [x] 11.2 Hook: on save in `app-support/`, run its tests
  - [x] 11.3 Root README: the two apps side by side, one table of what each pack changes

## Changes made while building

| Spec said | Built | Why |
|---|---|---|
| Pydantic field limits, then redact | Validators run `mode="before"`: redact and trim first, then the limits | The property test found 9 empty steps failing the 8-step limit, and a redacted text could grow past the length check |
| Category from the message | A follow-up with no category ("it still fails") takes the category of the earlier turn | Scenario 2 test: the draft said `other` for a VPN problem |
| Ticket time from the system clock | `TicketStore.clock` follows the server clock | API test: a P1 could never turn red in the demo, because the demo moves the server clock only |
| Classifier patterns | Words with an apostrophe ("CEO's") match | Unit test: "Reset the CEO's password" was not an account action |
| Redaction mark `[EMAIL]` | `[REDACTED:email]` (what the core writes) | Third-party detection read the wrong mark |
