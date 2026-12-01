"""Workflow steps of the support copilot.

Rules that hold in every step: every value kept in `state.data` is JSON-safe (a held run is saved
and resumed); a step that ends the run sets `goto = END`; earlier turns of the thread come from the
`threads` service and never become the request input. The model is called in `rewrite` (live
only), `generate_steps` and `draft_ticket` (live only).
"""
import hashlib
import json
import re
from dataclasses import asdict

from core.workflow import END, RunAbort, State, StepContext
from core.types import Unavailable
from plugins.rag import AccessContext, Evidence, Source
from support_app import llm_choice
from support_app.classify import access_target, account_target, classify
from support_app.threads import NotFound
from support_app.tickets import draft_with_model, rule_draft

ACTIONS = ("access_request", "account_action")
TICKET_FIRST = ("still_broken", "outage")


# -- helpers --------------------------------------------------------------------------------------


def _thread(ctx: StepContext):
    """(threads service, thread id, owner), or (None, "", owner) when the app passes no thread."""
    owner = ctx.ctx.request.user
    tid = ctx.ctx.request.meta.get("thread_id", "")
    store = ctx.services.get("threads")
    if store is None or not tid:
        return None, "", owner
    try:
        store.get(tid, owner)
    except NotFound:
        return None, "", owner
    return store, tid, owner


def _payload(state: State, ctx: StepContext, status: str, kind: str, **extra) -> dict:
    d = state.data
    return {"status": status, "kind": kind, "risk": ctx.risk, "intent": d["intent"], "category": d["category"],
            "priority": d["priority"], "triggers": list(d["triggers"]), "sources": d.get("sources", []), **extra}


def _source_line(s: dict, n: int) -> str:
    return f"[S{n}] {s['title']} v{s['version']} ({s['doc_id']})"


def _with_sources(text: str, sources: list[dict]) -> str:
    if not sources:
        return text
    return text + "\n\nSources:\n" + "\n".join(_source_line(s, i) for i, s in enumerate(sources, 1))


def step_lines(text: str) -> list[str]:
    """The steps of an answer, without numbers, bullets or source markers (for "steps tried")."""
    out = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", line).strip()
        line = re.sub(r"\s*\[S\d+\]", "", line).strip()
        if len(line.split()) >= 3:
            out.append(line[:160])
    return out[:8]


def _hold(state: State, ctx: StepContext, reason: str, draft: str, payload: dict) -> State:
    state.data["draft"] = draft
    state.data["result"] = payload
    state.data["review_view"] = {
        "question": state.data["input"], "draft": draft, "reason": reason, "risk": ctx.risk,
        "triggers": payload["triggers"], "sources": payload["sources"], "conflict": None,
    }
    state.needs_approval = reason
    state.goto = END
    return state


def _docs_version(ctx: StepContext) -> str:
    prints = sorted(ctx.service("rag").store.fingerprints().items())
    return hashlib.sha256(json.dumps(prints).encode()).hexdigest()[:16]


def _cache_ok(state: State, ctx: StepContext) -> bool:
    """Plain how-to questions only, with no earlier turns (a follow-up means something else)."""
    return ("cache" in ctx.services and ctx.risk == "low" and state.data["intent"] == "how_to"
            and not state.data.get("history_turns"))


def _make_draft(state: State, ctx: StepContext) -> dict:
    d = state.data
    rules = rule_draft(d["input"], d.get("previous", ""), d["category"], d["priority"], d.get("steps_tried", []))
    source = "rules"
    draft = rules
    if llm_choice.choice():
        def ask() -> str:
            return ctx.llm("ticket.v1", history=d.get("history", "(none)"), message=d["input"],
                           category=d["category"], priority=d["priority"])
        try:
            draft, source = draft_with_model(ask, rules)
        except RunAbort:
            draft, source = rules, "rules"
    out = draft.model_dump()
    store, tid, owner = _thread(ctx)
    draft_id = store.save_draft(tid, owner, out) if store else None
    ctx.extra["ticket_draft"] = {"source": source, "priority": out["priority"], "category": out["category"]}
    return {"fields": out, "draft_id": draft_id, "source": source}


# -- steps ----------------------------------------------------------------------------------------


def classify_message(state: State, ctx: StepContext) -> State:
    meta = ctx.ctx.request.meta
    c = classify(state.data["input"])
    intent = "open_ticket" if meta.get("intent") == "open_ticket" else c.intent
    state.data.update(intent=intent, category=c.category, priority=c.priority, triggers=list(c.triggers))
    ctx.extra["intent"] = intent  # labels only, for the ops view
    ctx.raise_risk(c.risk)
    store, tid, owner = _thread(ctx)
    if store:
        turns = store.history(tid, owner)
        state.data["history_turns"] = len(turns)
        state.data["history"] = store.history_text(tid, owner)
        state.data["previous"] = store.last_user_text(tid, owner)
        state.data["steps_tried"] = store.steps_tried(tid, owner)
        ctx.extra["thread"] = {"thread_id": tid, "turns_used": len(turns)}
        if state.data["category"] == "other" and state.data["previous"]:
            state.data["category"] = classify(state.data["previous"]).category  # "it still fails": what is "it"?
    return state


def open_ticket(state: State, ctx: StepContext) -> State:
    """The person confirmed a draft (its own governed request, so the ticket is audited)."""
    if state.data["intent"] != "open_ticket":
        return state
    store, tid, owner = _thread(ctx)
    draft_id = ctx.ctx.request.meta.get("draft_id", "")
    try:
        fields = store.take_draft(tid, owner, draft_id) if store else None
    except NotFound:
        fields = None
    if fields is None:
        state.output = "That ticket draft was already opened or has expired. Start a new message to make a new one."
        state.data["result"] = _payload(state, ctx, "not_found", "status")
        state.data["audit_decision"] = "blocked"
        state.goto = END
        return state
    ticket_id = ctx.tool("create_ticket", draft=fields, requester=owner, requester_role=ctx.ctx.request.role, thread_id=tid)
    state.output = f"Ticket {ticket_id} is open with priority {fields['priority']}. The support team will contact you."
    state.data["result"] = _payload(state, ctx, "answered", "ticket_opened", ticket_id=ticket_id, ticket=fields)
    state.data["audit_decision"] = "ticket_opened"
    state.goto = END
    return state


def cache_lookup(state: State, ctx: StepContext) -> State:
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


def rewrite(state: State, ctx: StepContext) -> State:
    """What to search for. A follow-up is read together with the thread."""
    d = state.data
    q = d["input"]
    if d.get("history_turns") and d.get("previous") and d["intent"] not in ACTIONS:
        q = f"{d['previous']} {d['input']}"  # demo: last question + new message
        if llm_choice.choice():
            try:
                one = ctx.llm("standalone.v1", history=d["history"], message=d["input"]).strip().splitlines()
                if one and 3 <= len(one[0].split()) <= 60:
                    q = one[0].strip().strip('"')
            except RunAbort:
                pass
    queries = [q]
    n = llm_choice.multi_query()
    if n > 0 and d["intent"] not in ACTIONS and "alt_queries" not in d:
        alts: list[str] = []
        try:
            for line in ctx.llm("multiquery.v1", question=q, n=n).splitlines():
                line = line.strip().lstrip("-*0123456789.) ").strip().strip('"')
                if 3 <= len(line.split()) and len(line) <= 300 and line.lower() != q.lower():
                    alts.append(line)
        except RunAbort:
            alts = []
        d["alt_queries"] = alts[:n]
        ctx.extra["multi_query"] = d["alt_queries"]
    d["queries"] = queries + d.get("alt_queries", [])
    d["search_question"] = q
    return state


def retrieve(state: State, ctx: StepContext) -> State:
    d = state.data
    if d["intent"] in TICKET_FIRST or d["priority"] == "P1":
        state.goto = "draft_ticket"  # an outage or a failed fix: a ticket, not more steps
        return state
    rag = ctx.service("rag")
    wider = d.get("attempt", 0) > 0
    found = rag.search_many(d["queries"], AccessContext(role=ctx.ctx.request.role), audit=ctx.extra,
                            top_k=rag.cfg.top_k + 3 if wider else None)
    if isinstance(found, Evidence):
        d["context"] = found.context
        d["sources"] = [asdict(s) for s in found.sources]
    else:
        d["sources"] = []
    if d["intent"] in ACTIONS:
        state.goto = "propose_action"  # the procedure (if readable) is shown to the approver
        return state
    if not isinstance(found, Evidence):
        state.goto = "no_evidence"
    return state


def generate_steps(state: State, ctx: StepContext) -> State:
    d = state.data
    try:
        d["text"] = ctx.llm(question=d["search_question"], context=d["context"], history=d.get("history", "(none)"))
    except RunAbort as stop:
        if isinstance(stop.result, Unavailable):
            state.goto = "no_evidence"  # no model: never guess, offer a ticket instead
            d["model_down"] = True
            return state
        raise
    return state


def verify(state: State, ctx: StepContext) -> State:
    d = state.data
    if "text" not in d:
        return state
    report = ctx.service("rag").verify_citations(d["text"], [Source(**s) for s in d["sources"]])
    if report.ok:
        state.goto = "decide"
        return state
    if d.get("attempt", 0) == 0:
        d["attempt"] = 1
        d.pop("text", None)
        state.goto = "retrieve"
        return state
    final = _with_sources(d["text"], d["sources"])
    return _hold(state, ctx, "uncited", final, _payload(state, ctx, "answered", "steps", steps=step_lines(d["text"])))


def propose_action(state: State, ctx: StepContext) -> State:
    """Access and account changes are proposals. The tool is a side effect: it always pauses for a lead."""
    d = state.data
    if d["intent"] not in ACTIONS:
        return state
    req = ctx.ctx.request
    if d["intent"] == "access_request":
        system, level = access_target(d["input"])
        tool, args = "grant_access", {"user": req.user, "system": system, "level": level}
        summary = f"Give {level} access to {system} for {req.user}"
    else:
        target, action = account_target(d["input"], req.user)
        tool, args = "reset_account", {"target": target, "action": action, "requester": req.user}
        summary = f"{action.replace('_', ' ').capitalize()} for {target} (asked by {req.user})"
    d["review_view"] = {  # what the lead sees while the tool call waits
        "question": d["input"], "draft": summary, "risk": ctx.risk, "triggers": list(d["triggers"]),
        "sources": d.get("sources", []), "conflict": None,
    }
    d["action_result"] = ctx.tool(tool, **args)
    d["action_summary"] = summary
    state.goto = "decide"
    return state


def draft_ticket(state: State, ctx: StepContext) -> State:
    d = state.data
    if d["intent"] not in TICKET_FIRST and d["priority"] != "P1":
        return state
    draft = _make_draft(state, ctx)
    if d["priority"] == "P1":
        text = "This looks like an outage, so I did not send you steps. I prepared a P1 ticket below. Open it so the support team is alerted."
    else:
        tried = len(d.get("steps_tried", []))
        text = (f"Sorry it still does not work. I prepared a ticket with the {tried} step(s) you already tried. "
                "Check it and open it.") if tried else "I prepared a ticket below. Check it and open it."
    state.output = text
    state.data["result"] = _payload(state, ctx, "answered", "ticket_draft", ticket_draft=draft["fields"],
                                    draft_id=draft["draft_id"], draft_source=draft["source"])
    state.goto = END
    return state


def decide(state: State, ctx: StepContext) -> State:
    d = state.data
    if "action_result" in d:  # the lead approved and the tool ran
        state.output = f"Done after approval by {d.get('human', {}).get('approver', 'a support lead')}: {d['action_result']}."
        d["result"] = _payload(state, ctx, "answered", "action_done", action=d["action_result"], summary=d["action_summary"])
        state.goto = END
        return state
    final = _with_sources(d["text"], d["sources"])
    payload = _payload(state, ctx, "answered", "steps", steps=step_lines(d["text"]))
    if ctx.risk == "high" and not d.get("human"):
        return _hold(state, ctx, "review:high_risk", final, payload)
    state.output = final
    d["result"] = payload
    if _cache_ok(state, ctx):
        ctx.service("cache").store(d["input"], ctx.ctx.request.role, _docs_version(ctx),
                                   {"text": final, "payload": payload}, doc_ids=[s["doc_id"] for s in d["sources"]])
    state.goto = END
    return state


def no_evidence(state: State, ctx: StepContext) -> State:
    """No readable procedure: never answer from memory; offer a ticket instead."""
    state.data["sources"] = []  # weak matches are not evidence and are not shown
    draft = _make_draft(state, ctx)
    state.output = ctx.render("no_evidence.v1")
    state.data["audit_decision"] = "abstained"
    state.data["result"] = _payload(state, ctx, "no_evidence", "ticket_draft", ticket_draft=draft["fields"],
                                    draft_id=draft["draft_id"], draft_source=draft["source"],
                                    model_down=bool(state.data.get("model_down")))
    state.goto = END
    return state
