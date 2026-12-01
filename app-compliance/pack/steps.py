"""Workflow steps of the compliance assistant.

Rules that hold in every step: the model is called only in `generate` and, when multi-query
is on, once in `retrieve` to rewrite the question; every value kept in
`state.data` is JSON-safe (a held run is saved and resumed); a step that holds a draft sets
`goto = END` so a later resume does not run the rest of the flow again.
"""
import hashlib
import json
from dataclasses import asdict

from compliance_app import llm_choice
from compliance_app.classify import classify
from core.workflow import END, RunAbort, State, StepContext
from core.types import Unavailable
from plugins.rag import AccessContext, Evidence, Source


def _add_trigger(state: State, name: str) -> None:
    if name not in state.data["triggers"]:
        state.data["triggers"].append(name)


def _source_line(s: dict, n: int) -> str:
    return f"[S{n}] {s['title']} v{s['version']} ({s['doc_id']})"


def _compose(state: State, ctx: StepContext, text: str, status: str) -> tuple[str, dict]:
    """The full text a person reads, and the data the page shows next to it."""
    sources = state.data.get("sources", [])
    parts = []
    if state.data.get("conflict_note"):
        parts.append(state.data["conflict_note"])
    parts.append(text)
    if sources:
        parts.append("Sources:\n" + "\n".join(_source_line(s, i) for i, s in enumerate(sources, 1)))
    payload = {
        "status": status,
        "risk": ctx.risk,
        "triggers": list(state.data["triggers"]),
        "sources": sources,
        "conflict": state.data.get("conflict"),
        "note": state.data.get("conflict_note", ""),
        "action": state.data.get("action_result"),
    }
    return "\n\n".join(parts), payload


def _hold(state: State, ctx: StepContext, reason: str, draft: str, payload: dict) -> State:
    """Keep the draft for a person. The requester sees only a status until it is decided."""
    state.data["draft"] = draft
    state.data["result"] = payload
    state.data["review_view"] = {
        "question": state.data["input"],
        "draft": draft,
        "reason": reason,
        "risk": ctx.risk,
        "triggers": payload["triggers"],
        "sources": payload["sources"],
        "conflict": payload["conflict"],
    }
    state.needs_approval = reason
    state.goto = END
    return state


# -- steps --------------------------------------------------------------------


def classify_request(state: State, ctx: StepContext) -> State:
    c = classify(state.data["input"])
    state.data["triggers"] = list(c.triggers)
    ctx.raise_risk(c.risk)
    return state


def _cache_ok(state: State, ctx: StepContext) -> bool:
    """Only plain low-risk questions use the cache: no trigger, no person, no action."""
    return "cache" in ctx.services and ctx.risk == "low" and not state.data["triggers"]


def _docs_version(ctx: StepContext) -> str:
    """Changes whenever any indexed document changes, so old cached answers stop matching."""
    prints = sorted(ctx.service("rag").store.fingerprints().items())
    return hashlib.sha256(json.dumps(prints).encode()).hexdigest()[:16]


def cache_lookup(state: State, ctx: StepContext) -> State:
    """Same question, same role, same documents: reuse the answer. It costs no model call.
    The scope is the role because the role alone decides which documents a person may read."""
    if not _cache_ok(state, ctx):
        return state
    hit = ctx.service("cache").lookup(state.data["input"], ctx.ctx.request.role, _docs_version(ctx))
    ctx.extra["cache"] = {"hit": hit is not None, **({"similarity": round(hit.similarity, 4)} if hit else {})}
    if hit is None:
        return state
    state.output = hit.value["text"]
    state.data["result"] = {**hit.value["payload"], "cached": True, "cache_similarity": round(hit.similarity, 4)}
    state.goto = END
    return state


def _wordings(state: State, ctx: StepContext) -> list[str]:
    """The question, plus model rewrites when multi-query is on. Asked once per run."""
    q = state.data["input"]
    n = llm_choice.multi_query()
    if n <= 0:
        return [q]
    if "alt_queries" not in state.data:
        alts: list[str] = []
        try:
            raw = ctx.llm("multiquery.v1", question=q, n=n)
            for line in raw.splitlines():
                line = line.strip().lstrip("-*0123456789.) ").strip().strip('"')
                if 3 <= len(line.split()) and len(line) <= 300 and line.lower() != q.lower():
                    alts.append(line)
        except RunAbort:
            alts = []  # no rewrite: search with the user's words only
        state.data["alt_queries"] = alts[:n]
        ctx.extra["multi_query"] = state.data["alt_queries"]
    return [q] + state.data["alt_queries"]


def retrieve(state: State, ctx: StepContext) -> State:
    rag = ctx.service("rag")
    wider = state.data.get("attempt", 0) > 0  # second try after a citation failure
    found = rag.search_many(
        _wordings(state, ctx),
        AccessContext(role=ctx.ctx.request.role),
        audit=ctx.extra,
        top_k=rag.cfg.top_k + 3 if wider else None,
    )
    if not isinstance(found, Evidence):
        state.data["abstain"] = found.reason
        state.goto = "abstain"
        return state
    state.data["context"] = found.context
    state.data["sources"] = [asdict(s) for s in found.sources]
    state.data["conflict"] = (
        {"topic": found.conflict.topic, "sources": [asdict(s) for s in found.conflict.sources]}
        if found.conflict
        else None
    )
    return state


def assess_conflict(state: State, ctx: StepContext) -> State:
    conflict = state.data.get("conflict")
    if not conflict:
        state.data["conflict_note"] = ""
        return state
    ctx.raise_risk("medium")
    _add_trigger(state, "conflict")
    a, b = conflict["sources"]
    label = lambda s: f"{s['title']} v{s['version']} ({s['doc_id']})"
    state.data["conflict_note"] = ctx.render("conflict.v1", topic=conflict["topic"], a=label(a), b=label(b))
    return state


def generate(state: State, ctx: StepContext) -> State:
    try:
        text = ctx.llm(
            question=state.data["input"],
            context=state.data["context"],
            conflict_note=state.data.get("conflict_note", ""),
        )
    except RunAbort as stop:
        if isinstance(stop.result, Unavailable) and ctx.risk in ("medium", "high"):
            # No model reachable. A person decides, and sees the raw excerpts as the draft.
            excerpts = "\n".join(
                f"- {s['evidence'].strip().splitlines()[-1][:200]} [S{i}]." for i, s in enumerate(state.data["sources"], 1)
            )
            final, payload = _compose(state, ctx, excerpts, "answered")
            return _hold(state, ctx, "review:model_unavailable", final, payload)
        raise
    state.data["text"] = text
    return state


def verify(state: State, ctx: StepContext) -> State:
    if "text" not in state.data:  # a hold already took over (model unavailable)
        return state
    sources = [Source(**s) for s in state.data["sources"]]
    report = ctx.service("rag").verify_citations(state.data["text"], sources)
    if report.ok:
        return state
    if state.data.get("attempt", 0) == 0:
        state.data["attempt"] = 1
        state.goto = "retrieve"  # one wider search, then generate again
        return state
    final, payload = _compose(state, ctx, state.data["text"], "answered")
    return _hold(state, ctx, "uncited", final, payload)


def propose_action(state: State, ctx: StepContext) -> State:
    """The assistant may propose an action. The tool is a side effect, so it always pauses for a person."""
    if "action_request" not in state.data["triggers"]:
        return state
    summary = state.data["input"][:120]
    state.data["review_view"] = {  # what the approver sees if the tool call pauses
        "question": state.data["input"],
        "draft": f"Create an exception request: \"{summary}\" (asked by the {ctx.ctx.request.role} role)",
        "risk": ctx.risk,
        "triggers": list(state.data["triggers"]),
        "sources": state.data.get("sources", []),
        "conflict": state.data.get("conflict"),
    }
    state.data["action_result"] = ctx.tool(
        "create_exception_request", summary=summary, requester_role=ctx.ctx.request.role
    )
    return state


def decide(state: State, ctx: StepContext) -> State:
    final, payload = _compose(state, ctx, state.data["text"], "answered")
    reason = None
    if not state.data.get("human"):  # a person already looked at this run
        conflict, triggers = state.data.get("conflict"), state.data["triggers"]
        if conflict and ctx.risk in ("medium", "high"):
            reason = f"conflict:{conflict['topic']}"
        elif "regulatory" in triggers:
            reason = "review:regulatory"
        elif "exception_request" in triggers:
            reason = "review:exception"
        elif ctx.risk == "high":
            reason = "review:high_risk"
    if reason:
        return _hold(state, ctx, reason, final, payload)
    state.output = final
    state.data["result"] = payload
    if _cache_ok(state, ctx) and not state.data.get("human") and not state.data.get("action_result"):
        ctx.service("cache").store(
            state.data["input"], ctx.ctx.request.role, _docs_version(ctx),
            {"text": final, "payload": payload}, doc_ids=[s["doc_id"] for s in payload["sources"]],
        )
    state.goto = END
    return state


def abstain(state: State, ctx: StepContext) -> State:
    """No evidence: say so, never answer from memory, and ask the document owners to look."""
    rag = ctx.service("rag")
    access = AccessContext(role=ctx.ctx.request.role)
    # Same access filter: only old versions THIS role may read can show up.
    stale = isinstance(rag.search(state.data["input"], access, include_old=True), Evidence)
    kind = "stale_index" if stale else "no_evidence"
    task_id = ctx.tool("open_doc_review", kind=kind, role=ctx.ctx.request.role, hint=state.data["input"][:120])
    extra = "The documents I found on this topic are out of date. " if stale else ""
    state.output = ctx.render("abstain.v1", extra=extra)
    state.data["audit_decision"] = "abstained"
    state.data["result"] = {
        "status": "abstained",
        "risk": ctx.risk,
        "triggers": list(state.data["triggers"]),
        "sources": [],
        "conflict": None,
        "note": "",
        "action": None,
        "review_task_id": task_id,
        "stale": stale,
    }
    state.goto = END
    return state
