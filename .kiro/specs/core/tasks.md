# Governed Core: Tasks

Order matters. Each task ends with passing tests.

- [x] 1. Project setup
  - [x] 1.1 `pyproject.toml` (Python 3.11, pytest, hypothesis, pyyaml), MIT `LICENSE`, `README.md` stub
  - [x] 1.2 `core/types.py` with `Request`, `Response`, `Result` variants
- [x] 2. Prompts (R6)
  - [x] 2.1 Loader and header parser
  - [x] 2.2 Render with variable check
  - [x] 2.3 Property test: unknown variable always raises
- [x] 3. Providers and router (R1)
  - [x] 3.1 `Provider` protocol and `FakeProvider` (can be told to fail or time out)
  - [x] 3.2 Router: pick by risk, retry, fallback, `Unavailable`
  - [x] 3.3 Property tests: model always approved; all fail gives `Unavailable`
- [x] 4. Guardrails (R2)
  - [x] 4.1 `Check` protocol and runner
  - [x] 4.2 injection, pii, max_length checks
  - [x] 4.3 Property tests: redacted text has no PII; blocked input never hits a provider
- [x] 5. Budget (R3)
  - [x] 5.1 Ledger with per-user and total spend
  - [x] 5.2 Quota, rate limit, saver mode, exhausted mode
  - [x] 5.3 Property tests: spend never decreases; past 100% only `critical` passes
- [x] 6. Audit (R4)
  - [x] 6.1 JSONL writer with hash chain
  - [x] 6.2 `verify()`
  - [x] 6.3 Property test: any byte change is caught
- [x] 7. Workflow (R5)
  - [x] 7.1 Runner, state, `max_steps`
  - [x] 7.2 Tool allowlist and `side_effect` approval pause
  - [x] 7.3 Property tests: step cap; unlisted tool never runs
- [x] 8. Wire together
  - [x] 8.1 `pack.py` loader and validation
  - [x] 8.2 `Governed.handle()` follows the path in design.md
  - [x] 8.3 End-to-end test with `packs/example`
- [x] 9. Kiro setup
  - [x] 9.1 Steering: `product.md`, `tech.md`, `structure.md`
  - [x] 9.2 Hook: run `pytest -q` when a file in `core/` is saved
  - [x] 9.3 Hook: block commits that add `.env` or API keys
- [ ] 10. Next specs (not now): `rag`, `hitl`, `evals`, `observability`, `app-compliance`, `app-support`
