from core.workflow import State, StepContext


def write(state: State, ctx: StepContext) -> State:
    text = ctx.llm(question=state.data["input"])
    if "hold" in state.data["input"]:  # a step asks for a human before anything is shown
        state.data["draft"] = text
        state.data["review_view"] = {"question": state.data["input"], "draft": text}
        state.needs_approval = "review:manual"
        return state
    state.output = text
    return state


def act(state: State, ctx: StepContext) -> State:
    if "pay" in state.data["input"]:
        ctx.tool("send_payment", amount=5, to="bob")  # side effect: needs approval, runs once
        state.output = (state.output or "") + "\nPayment sent."
    return state
