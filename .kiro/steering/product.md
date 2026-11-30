# Product

Governed Core is a small template. It gives any AI app six controls: providers + router, guardrails, budget, audit, workflow, prompts.

- An app is a **pack** (`packs/<name>/`): `config.yaml`, `prompts/`, `steps.py`, `tools.py`. The core is never edited for an app.
- The core has **no domain words**. Words like "bank", "ticket" or "policy" belong only in packs.
- The core runs with **no API keys** (`FakeProvider`). Real providers sit behind the same `Provider` interface.
- Expected failures are **values** (`Blocked`, `Pending`, `Unavailable`, `BudgetExhausted`), never exceptions to the caller.
- Every request writes **exactly one** audit record, including blocked and failed ones.
- Optional parts (RAG, human approval queue, evals, observability) are plugins with their own spec. Do not add them to the core.
