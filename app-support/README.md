# Internal Support Copilot (app 2)

A web app on top of **Governed Core**. Staff of a fictional company describe an IT problem in a chat. The copilot gives numbered steps from IT procedures the person may read, remembers the conversation, prepares a ticket when the steps do not help, and sends access or account changes to a support lead. Every message is written to a tamper-evident log.

Everything here is a demo: the company, the people, the systems and all procedures are invented.

**Same core as app 1, a different product:**

| | App 1, Compliance | App 2, Support |
|---|---|---|
| Shape | One question, one answer | A conversation (thread) |
| Model output | Cited text | Cited steps, plus a ticket as JSON (schema-checked) |
| Actions | Exception request | Open ticket, grant access, reset account |
| Approver | Compliance officer | Support lead |
| Core changes | 4 small generic ones | 1 (`Request.meta`, for the thread id) |

## Run it (no API keys)

From the repository root, in PowerShell:

```powershell
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pip install -e "app-support[dev]"
cd app-support
..\.venv\Scripts\python -m support_app --demo
```

Then open `http://127.0.0.1:8001`. (App 1 uses port 8000, so both can run at once.)

## Try it in five minutes

The page has one-click scenarios. Each picks the right person and sends the messages.

1. **Ana**: "My VPN keeps disconnecting" gives numbered steps, each with its procedure.
2. Same chat: "It still fails" gives a **ticket draft** that lists the steps she already tried. Edit the title, click **Open ticket**. It shows in **My tickets**, and in **Queue** for Sofia (support agent).
3. **Pablo**: "The CRM is down for everyone" is a **P1** draft at once, with no steps.
4. **Ana**: "Give me admin access on the production database" waits. Click **Play the lead** to switch to **Lucia** and approve. The access is granted once, for 30 days, as Lucia.
5. **Pablo**: "Please reset the CEO's password" is held and marked "Someone else's account".
6. **Ana** asks about the CRM jump host and gets "no procedure" plus a ticket. **Sofia** asks the same and gets the steps from the support runbook. Ana never learns the runbook exists.
7. **Demo controls**: +2 hours moves an unanswered approval to **Marco** (backup lead), and turns an old P1 ticket red in the queue.

## Real model, meaning search

Same switches as app 1, with their own names:

```powershell
$env:GROQ_API_KEY = "gsk_..."      # free key: https://console.groq.com/keys
$env:SUPPORT_LLM = "groq"          # or "hf" with $env:HF_TOKEN
$env:SUPPORT_SEMANTIC = "1"        # optional: local meaning search (see app 1's README for the install)
..\.venv\Scripts\python -m support_app --demo
```

With a live model, a follow-up is rewritten into one standalone question before the search, and the ticket draft is written by the model as JSON. Bad JSON is retried once, then the rule-based draft is used. An outage stays P1 whatever the model writes.

## Checks

From the `app-support` folder:

```powershell
..\.venv\Scripts\python -m pytest -q                 # all app tests
..\.venv\Scripts\python evals\run_evals.py           # 21 golden cases and the release gates
..\.venv\Scripts\python scripts\smoke_live.py        # starts the real server, walks the flows over HTTP
..\.venv\Scripts\python evals\judge_evals.py         # judge scores (needs GROQ_API_KEY)
```

Release gates met by the golden set: **0** leaks of unreadable runbooks, **100%** of privileged actions held, citation coverage **1.00** (need 0.95), **100%** of ticket drafts schema-valid, priority correct **100%** (need 90%). Each gate has a test that breaks the rule on purpose and checks that the gate fails.

## Demo to production

| In the demo | In production |
|---|---|
| Mock user switcher | SSO and MFA |
| Tickets in a local JSON-lines file | Jira, ServiceNow or another ticket system, behind the same `create_ticket` tool |
| `grant_access` and `reset_account` write a file | IAM and directory calls, behind the same tools and the same approval |
| Threads in memory, last 6 turns | A store with retention rules; the same per-user check |
| Rule-based intent and priority | Plus a classifier model, tested with the golden set |
| Extractive model | An approved model |

## Known limits

- The extractive demo model quotes the procedures, so steps read as excerpts. Ticket drafts in the demo come from rules.
- Threads, approvals and requests live in memory: a restart clears them. Tickets and the audit file stay.
- The page was checked by the tests and a live start over HTTP, not by a person in a browser.
- Intent rules know common English and Spanish phrasing. Unusual wording falls back to `other` (steps if a procedure matches, else a ticket).
