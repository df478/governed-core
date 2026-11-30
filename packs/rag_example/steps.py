from core.workflow import State, StepContext
from plugins.rag import AccessContext, Evidence, NoEvidence


def ask(state: State, ctx: StepContext) -> State:
    rag = ctx.service("rag")
    question = state.data["input"]
    found = rag.search(question, AccessContext(role=ctx.ctx.request.role), audit=ctx.extra)

    if isinstance(found, NoEvidence):  # abstain: never answer without evidence
        state.data["abstained"] = found.reason
        state.output = "I could not find evidence for this in the documents you may read."
        return state

    assert isinstance(found, Evidence)
    if found.conflict:  # sources disagree: a human decides
        state.data["conflict"] = found.conflict.topic
        state.needs_approval = f"conflict:{found.conflict.topic}"
        return state

    text = ctx.llm(question=question, context=found.context)
    report = rag.verify_citations(text, found.sources)
    if report.unknown_markers:  # the model cited something that does not exist
        state.needs_approval = "bad_citations"
        return state
    lines = [f"[S{i}] {s.title} v{s.version} ({s.doc_id})" for i, s in enumerate(found.sources, 1)]
    state.output = text + "\n\nSources:\n" + "\n".join(lines)
    return state
