"""Explain one request: turn its audit record into the path it took through the controls.

Used by the apps' "Show the path" panels and by the MCP server's ``explain_request`` tool. It reads
only the audit record, so it explains exactly what was recorded, nothing more. No domain words.
"""
from __future__ import annotations

from typing import Any, Iterable

# status: ok (passed), warn (passed with a change, for example redacted or fallback model),
# stop (the request ended here), wait (a person must act), skip (not used for this request)
OK, WARN, STOP, WAIT, SKIP = "ok", "warn", "stop", "wait", "skip"


def _events(rec: dict, name: str) -> list[dict]:
    return [e for e in rec.get("steps", []) if isinstance(e, dict) and e.get("event") == name]


def _stage(key: str, label: str, status: str, detail: str, **data: Any) -> dict[str, Any]:
    return {"key": key, "label": label, "status": status, "detail": detail, **({"data": data} if data else {})}


def explain(rec: dict) -> dict[str, Any]:
    """The ordered stages of one audit record (a request, or the resume of a held request)."""
    decision = rec.get("decision", "?")
    stages: list[dict] = []
    stopped = False

    def add(st: dict) -> None:
        nonlocal stopped
        if stopped and st["status"] != SKIP:
            st = {**st, "status": SKIP, "detail": "not reached"}
        stages.append(st)
        if st["status"] == STOP:
            stopped = True

    resumed = rec.get("resumes")
    if resumed:
        h = rec.get("human") or {}
        add(_stage("human", "Person decided", OK if h.get("action") != "reject" else STOP,
                   f"{h.get('approver', '?')} chose {h.get('action', '?')}"
                   + (" with their own text" if h.get("corrected") else ""), resumes=resumed))

    # 1. labels and input checks
    if _events(rec, "bad_meta"):
        add(_stage("input", "Input checks", STOP, "request labels were not allowed"))
    guard_in = [e for e in _events(rec, "guardrail") if e.get("stage") == "input"]
    block = next((e for e in guard_in if e.get("action") == "block"), None)
    redacted = [str(e.get("check", "?")) for e in guard_in if e.get("action") == "redact"]
    if not resumed and not _events(rec, "bad_meta"):
        if block:
            add(_stage("input", "Input checks", STOP, f"blocked by the {block.get('check', '?')} check ({block.get('reason', '')})"))
        else:
            add(_stage("input", "Input checks", WARN if redacted else OK,
                       f"passed; {', '.join(redacted)} removed" if redacted else "passed"))

    # 2. budget
    refused = _events(rec, "budget_refused")
    if refused:
        add(_stage("budget", "Budget", STOP, f"refused ({refused[0].get('reason', '')})"))
    elif not resumed:
        add(_stage("budget", "Budget", OK, "within limits"))

    # 3. cache (plugin, when the app records it)
    cache = rec.get("cache")
    if isinstance(cache, dict):
        hit = bool(cache.get("hit"))
        add(_stage("cache", "Answer cache", OK, f"reused a stored answer (similarity {cache.get('similarity')}), no model call"
                   if hit else "no stored answer"))

    # 4. search (plugin)
    retrieval = rec.get("retrieval") or []
    if retrieval:
        last = retrieval[-1]
        docs = sorted({d.get("doc_id", "?") for d in rec.get("documents", [])})
        found = last.get("result") == "evidence"
        q = last.get("queries", 1)
        detail = (f"{len(docs)} document(s) the role may read: {', '.join(docs)}" if found
                  else "nothing the role may read matched")
        if q and q > 1:
            detail += f"; searched {q} wordings"
        if len(retrieval) > 1:
            detail += f"; searched {len(retrieval)} times (a wider retry)"
        if last.get("conflict"):
            detail += "; two sources disagree"
        add(_stage("search", "Search", OK if found else WARN, detail, documents=docs))

    # 5. workflow steps and risk
    steps = [str(e.get("step", "?")) for e in _events(rec, "step_start")]
    risk_up = _events(rec, "risk_raised")
    if steps:
        risk = f"risk {rec.get('risk_initial', '?')}" + (f" raised to {rec.get('risk')}" if risk_up else "")
        add(_stage("workflow", "Workflow", OK, f"{len(steps)} steps: {' > '.join(steps)}; {risk}", steps=steps))

    # 6. model
    ok = _events(rec, "model_ok")
    errs = _events(rec, "model_error")
    if ok or errs:
        models = [str(e.get("model", "?")) for e in ok]
        detail = f"{len(ok)} call(s) to {', '.join(dict.fromkeys(models)) or 'none'}"
        detail += f"; {rec.get('tokens_in', 0)} tokens in, {rec.get('tokens_out', 0)} out, ${rec.get('cost', 0):.5f}"
        if errs:
            detail += f"; {len(errs)} failed attempt(s) first"
        add(_stage("model", "Model", (WARN if errs else OK) if ok else STOP, detail if ok else f"all models failed ({len(errs)} attempts)"))
    else:
        add(_stage("model", "Model", SKIP, "no model call"))

    # 7. tools
    tools = rec.get("tools") or []
    for t in tools:
        status = {"ok": OK, "needs_approval": WAIT, "denied": STOP}.get(t.get("status"), WARN)
        who = f", approved by {t['approved_by']}" if t.get("approved_by") else ""
        add(_stage("tool", f"Tool {t.get('tool', '?')}", status,
                   {"ok": f"ran once{who}", "needs_approval": "paused: a person must approve this exact call",
                    "denied": "not allowed in this step"}.get(t.get("status"), t.get("status", "?"))))

    # 8. human review
    pauses = _events(rec, "pause")
    if decision == "pending" or pauses:
        add(_stage("review", "Human review", WAIT, "held for a person" + (f" ({pauses[0].get('reason')})" if pauses else "")))

    # 9. output checks
    guard_out = [e for e in _events(rec, "guardrail") if e.get("stage") == "output"]
    out_block = next((e for e in guard_out if e.get("action") == "block"), None)
    if out_block:
        add(_stage("output", "Output checks", STOP, f"blocked by the {out_block.get('check', '?')} check"))
    elif rec.get("output") is not None:
        red = [str(e.get("check", "?")) for e in guard_out if e.get("action") == "redact"]
        add(_stage("output", "Output checks", WARN if red else OK, f"passed; {', '.join(red)} removed" if red else "passed"))

    # 10. audit
    stages.append(_stage("audit", "Audit log", OK, f"record {str(rec.get('hash', ''))[:10]}... chained to {str(rec.get('prev_hash', ''))[:10]}...",
                         hash=rec.get("hash"), prev_hash=rec.get("prev_hash")))
    return {"request_id": rec.get("request_id"), "decision": decision, "risk": rec.get("risk"),
            "duration_ms": rec.get("duration_ms"), "resumes": resumed, "stages": stages}


def explain_chain(records: Iterable[dict], request_id: str) -> list[dict[str, Any]]:
    """A request and every resume that followed it (a held request can be resumed more than once)."""
    recs = [r for r in records if "event" not in r]
    chain, want = [], {request_id}
    for r in recs:
        if r.get("request_id") in want or r.get("resumes") in want:
            chain.append(explain(r))
            want.add(r.get("request_id"))
    return chain


def with_model_names(chain: list[dict[str, Any]], names: dict[str, str]) -> list[dict[str, Any]]:
    """Show the real model behind each slot name (claude-haiku -> openai/gpt-oss-20b) in the Model step."""
    if not names:
        return chain
    out = []
    for t in chain:
        stages = []
        for s in t["stages"]:
            if s["key"] == "model":
                detail = s["detail"]
                for slot, real in names.items():
                    detail = detail.replace(slot, real)
                s = {**s, "detail": detail}
            stages.append(s)
        out.append({**t, "stages": stages})
    return out


def requester_view(chain: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the person who asked may see. While the request still waits for a reviewer, hide which
    documents were found (held evidence never reaches the requester); everything else stays."""
    if not chain or chain[-1]["decision"] != "pending":
        return chain
    out = []
    for t in chain:
        stages = []
        for s in t["stages"]:
            if s["key"] == "search" and s["status"] != SKIP:
                s = {"key": "search", "label": s["label"], "status": s["status"], "detail": "searched; sources are shown after the review"}
            stages.append(s)
        out.append({**t, "stages": stages})
    return out
