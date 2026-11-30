# Governed Core: Requirements

Governed Core is a small Python template. It gives any AI app six built-in controls: providers, guardrails, budget, audit, workflow and prompts. An app is a `pack/` folder. The core code never changes per app.

## Scope rules

- The core has no domain words. No "bank", no "ticket". Those live in packs.
- The core runs with no API keys. A `FakeProvider` is built in.
- Optional parts (`rag`, `hitl`, `evals`, `observability`) are plugins. They are not part of this spec.

## R1. Providers and router

User story: As an app builder, I swap LLMs by editing config, not code.

1. WHEN a pack lists models THEN the core SHALL load each through one `Provider` interface: `complete(request) -> response` with `text`, `tokens_in`, `tokens_out`.
2. THE core SHALL ship `FakeProvider` (no network, deterministic) and one real adapter stub.
3. WHEN a request has a `risk` level THEN the router SHALL pick the model mapped to that level in `config.yaml`.
4. IF a provider raises an error or passes `timeout_s` THEN the router SHALL retry with backoff, then use the next model in the `fallback` list.
5. IF every model fails THEN the router SHALL return a `Unavailable` result. It SHALL NOT invent text.
6. A model SHALL be called only if it is on the pack's `approved_models` list.

## R2. Guardrails

User story: As an owner, I block bad input and bad output before they cause harm.

1. THE core SHALL run input checks before any model call, and output checks after.
2. Checks SHALL be plugins with one shape: `check(text, ctx) -> Pass | Block(reason) | Redact(text)`.
3. THE core SHALL ship checks for: prompt injection phrases, PII patterns (email, phone, ID number), and a max length.
4. WHEN an input check returns `Block` THEN the core SHALL NOT call any model.
5. WHEN an output check returns `Redact` THEN the user SHALL see only the redacted text.
6. EVERY block or redact SHALL be written to the audit log.

## R3. Budget

User story: As an owner, I cap spend per user and per month.

1. THE core SHALL read prices per 1M tokens per model from `config.yaml`.
2. THE core SHALL track spend per user and in total.
3. BEFORE a call THEN the core SHALL check the user quota, the rate limit and the monthly cap.
4. WHEN spend reaches `saver_threshold` (default 80%) THEN the core SHALL enter saver mode: use the cheapest model and a lower `max_tokens`.
5. WHEN spend reaches 100% THEN the core SHALL allow only requests marked `critical`. All others SHALL get `BudgetExhausted`.
6. Spend SHALL never be below zero and never go down when a call is added.

## R4. Audit

User story: As an auditor, I see what happened, who asked and why.

1. THE core SHALL write one record per request to an append-only JSONL file.
2. A record SHALL hold: `request_id`, `user`, `role`, `input`, `steps`, `tools`, `model`, `tokens_in`, `tokens_out`, `cost`, `output`, `decision`, `timestamp`.
3. Each record SHALL include the hash of the record before it (hash chain).
4. WHEN `verify()` runs THEN the core SHALL report the first broken link, or `ok`.
5. THE core SHALL NOT offer any call that edits or deletes a record.
6. THE audit text fields SHALL pass through the redaction checks from R2.

## R5. Workflow

User story: As an app builder, I define steps and states in config.

1. A pack SHALL list its steps in `config.yaml` as an ordered list with named states.
2. THE core SHALL run each step as `step(state) -> state`. Each step SHALL be a plain Python function.
3. THE core SHALL record every state change in the audit log.
4. A step MAY return `needs_approval`. THEN the core SHALL pause the run and return a `Pending` result. (The `hitl` plugin resumes it.)
5. A tool SHALL run only if it is on the step's `allowed_tools` list. A tool with `side_effect: true` SHALL need approval.
6. THE core SHALL stop a run after `max_steps` to prevent loops.

## R6. Prompts

User story: As an owner, I know which prompt text made which answer.

1. Prompts SHALL be files in `pack/prompts/`, one per name and version, e.g. `answer.v2.md`.
2. Each prompt SHALL have a header: `version`, `owner`, `models`, `variables`.
3. WHEN a prompt is rendered THEN the core SHALL reject any variable not in the header.
4. THE audit record SHALL store the prompt name and version used.
5. THE core SHALL fail at startup if a pack points to a prompt that does not exist.

## Out of scope for this spec

RAG, human approval queue, evals, dashboards, a web UI. Each gets its own spec after the core works.
