# Governed Core: Design

## One request, one path

```
request -> guardrails(in) -> budget.check -> workflow
              |                                |
            Block                       step -> prompts.render -> router -> provider
                                          |                         |
                                    tool (allowed?)            retry / fallback
                                          |
                      guardrails(out) -> budget.add -> audit.write -> result
```

Every arrow that can stop the run writes to `audit`.

## Layout

```
governed-core/
  core/
    types.py        Request, Response, Result, Decision
    providers.py    Provider protocol, FakeProvider, BedrockProvider (stub)
    router.py       pick model, retry, fallback
    guardrails.py   Check protocol + injection, pii, length
    budget.py       Ledger, quota, rate limit, saver mode
    audit.py        AuditLog (JSONL, hash chain, verify)
    workflow.py     Runner, Step, state, tool allowlist
    prompts.py      Prompt loader, header parse, render
    pack.py         load pack/config.yaml, validate
    app.py          Governed(pack).handle(request) -> Result
  packs/example/    tiny pack used by tests
  tests/
  pyproject.toml
```

## Key types

```python
@dataclass(frozen=True)
class Request:
    user: str; role: str; text: str
    risk: str = "low"          # low | medium | high
    critical: bool = False

@dataclass(frozen=True)
class Response:
    text: str; tokens_in: int; tokens_out: int; model: str

Result = Answer | Blocked | Pending | Unavailable | BudgetExhausted
```

## Interfaces (the 3 plug points)

```python
class Provider(Protocol):
    name: str
    def complete(self, prompt: str, max_tokens: int, timeout_s: float) -> Response: ...

class Check(Protocol):
    def check(self, text: str, ctx: Ctx) -> Pass | Block | Redact: ...

Step = Callable[[State, Ctx], State]     # a workflow step
```

A pack adds a provider, a check or a step by naming it in `config.yaml`. No core edits.

## Pack config (`pack/config.yaml`)

```yaml
name: example
approved_models: [fake-small, fake-large]
routing:   { low: fake-small, medium: fake-large, high: fake-large }
fallback:  [fake-small]
timeout_s: 10
retries: 2
budget:
  monthly_usd: 50
  per_user_usd: 2
  rate_per_min: 20
  saver_threshold: 0.8
prices:                       # USD per 1M tokens
  fake-small: { in: 1.0, out: 5.0 }
  fake-large: { in: 3.0, out: 15.0 }
guardrails:
  input:  [injection, pii, max_length]
  output: [pii]
workflow:
  max_steps: 8
  steps:
    - { name: answer, fn: steps.answer, prompt: answer.v1, allowed_tools: [] }
```

## Decisions

| Choice | Why | Cost |
|---|---|---|
| Python, dataclasses, no web framework in core | Small, easy to read | Pack adds its own API |
| Protocols, not base classes | Plugins need no import from core | Less IDE help |
| JSONL + hash chain for audit | No database, still tamper-evident | One writer at a time |
| Costs from config, not provider | Same math for every model | Prices go stale; test checks they exist |
| `FakeProvider` first-class | Judges run it with no keys | Real adapters need extra testing |
| Steps are functions, not a graph engine | Lean | No branches (a step may jump by returning a state name) |

## Properties to test (property-based, Hypothesis)

| Part | Property |
|---|---|
| budget | Spend never goes down. Total equals sum of calls. Past 100%, a non-critical request is always refused. |
| router | Result model is always in `approved_models`. With all providers failing, result is `Unavailable`. |
| guardrails | After `Redact`, no PII pattern matches the text. A `Block` input never reaches a provider. |
| audit | Any change to any byte of a record makes `verify()` fail. Appending keeps old links valid. |
| workflow | Never more than `max_steps` steps. A tool not in the allowlist never runs. |
| prompts | A variable outside the header always raises. |

## Errors

All failures return a typed `Result`. The core does not raise to the caller for expected cases. Startup config errors raise `PackError` with the file and key.
