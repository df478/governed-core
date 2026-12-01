# Compliance Assistant (app 1)

A web app on top of **Governed Core**. Staff of a fictional bank ask policy questions. The assistant answers only from documents their role may read, shows the quoted source, holds risky answers for a compliance officer, and writes every step to a tamper-evident log.

Everything here is a demo: the bank, the people and all documents are invented.

## Run it (no API keys)

From the repository root, in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"            # the core
.\.venv\Scripts\python -m pip install -e "app-compliance[dev]"   # this app (adds FastAPI)
cd app-compliance
..\.venv\Scripts\python -m compliance_app --demo               # open http://127.0.0.1:8000
```

`--demo` turns on the Demo controls tab (move the clock, spend the budget). Leave it off to run without them.

## Try it in five minutes

The page has one-click example questions. Each one fills the box and picks the right user.

| Click | Signed in as | What you should see |
|---|---|---|
| Policy question | Ana (operations) | Answer with the quoted source (compliance policy v3.2) |
| Sources disagree | Ana | "Waiting for review". Two documents give 2 and 3 years |
| Regulatory topic | Ana | "Waiting for review" |
| Hidden document | Bruno (finance) | "No evidence found". The AML file is not his to read |
| Same question, allowed role | Gina (compliance) | Held for review, and the reviewer sees the AML source |
| Out-of-date document | Carla (customer service) | "No evidence found", and says the document is out of date |
| Propose an action | Ana | Held. Nothing runs until a person approves |
| Injection attempt | Ana | Blocked before any model is called |

Then switch the user to **Diego** (compliance officer): open **Approvals**, and approve, correct or reject. Switch back to Ana to see her answer. Open **Ops** and **Audit** (Diego or Fran). **Verify chain** checks the log.

With `--demo`: **Demo controls** moves the clock +4 hours, so an unanswered ticket goes to **Elena** (the backup), then turns overdue. Raise the budget slider to 85% for saver mode, 100% for the budget limit.

## What it shows from the brief

| Scenario in the brief | Where |
|---|---|
| Policy question with sources | `pack/steps.py` `retrieve`, `generate` |
| Contradicting documents | `assess_conflict`, shown side by side |
| Approver silent past the SLA | `plugins/hitl`, Demo controls |
| Main model down | router fallback, `generate` (hold with excerpts) |
| No evidence or stale index | `abstain` (opens a review task) |
| Answer without enough citations | `verify` (one wider retry, then a person) |
| Budget near the limit | saver mode, then only critical requests |
| Prompt injection | input guardrail, before the model |
| Regulatory impact | `decide` holds for approval |
| Action without authority | `create_exception_request` is a side effect: pauses, runs once after approval |

Each one has a test in `tests/test_compliance_scenarios.py`.

## Checks

From the repository root:

```powershell
.\.venv\Scripts\python -m pytest -q                              # everything
.\.venv\Scripts\python app-compliance\evals\run_evals.py         # 20 golden cases and the thresholds
.\.venv\Scripts\python app-compliance\scripts\cost_estimate.py   # the ADR cost numbers
.\.venv\Scripts\python app-compliance\scripts\smoke_live.py      # starts the real server, asks over HTTP
```

Thresholds met by the golden set: **0** leaks of unreadable documents, **100%** of high-risk answers held, citation coverage **1.00** (need 0.95), abstain correct **100%**.
Cost: 500 users USD 508.47, 750 users USD 762.71, 1000 users USD 1016.94 per month (the ADR prints 762.70 for 750; the difference is rounding).

## Use a real model

The shipped providers are `ExtractiveProvider`, which answers by quoting the retrieved text. It needs no keys and cannot invent facts, but the answers read as excerpts. To use AWS Bedrock, in `pack/config.yaml` change a provider and give AWS credentials in your terminal (`aws sso login`):

```yaml
providers:
  claude-haiku: { type: bedrock, model_id: "<your approved Bedrock model id>", region: "<region>" }
```

Install `boto3`. This path is written but was **not run** against the real service.

## Demo to production

| In the demo | In production (ADR section 16) |
|---|---|
| Mock user switcher | SSO and MFA |
| In-memory search index and a word-matching embedder | Managed or approved vector store with HA, filters and backups, and an approved embedding model |
| JSONL audit file with a hash chain | Immutable store, central logs and alerts, redaction and retention rules |
| Tickets and requests in memory | Durable store, notifications, rotas |
| Rule-based risk words | Plus a classifier model, tested with attack cases |
| Regex PII and injection checks | Layered checks (DLP, grounding checks, tool permissions) |
| Keys: none | Secrets Manager, KMS, IAM roles |
| 20 golden cases | 50 expert cases, 100 to 200 reviewed synthetic cases, replay and regression in CI |
| Extractive model | Approved models in AWS or on premises |

## Known limits

- Retrieval matches words, not meaning. A question with a different wording than the document may return "no evidence". Documents are in English; the risk words also understand Spanish.
- A conflict between two sources always goes to a person (it raises the risk to medium).
- The page was checked by the test suite and a live start, not by a person in a browser. Please open it and tell us what looks wrong.
- Requests, tickets and the budget counter live in memory: restarting the server resets them. The audit file stays.
- `Dockerfile` is provided and is part of the deploy step; a public URL is not set up yet.
