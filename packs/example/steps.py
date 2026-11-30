from core.workflow import State, StepContext


def answer(state: State, ctx: StepContext) -> State:
    question = state.data["input"]
    state.output = ctx.llm(question=question)
    return state
