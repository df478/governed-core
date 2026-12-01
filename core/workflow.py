"""R5: ordered steps with state, a tool allowlist, approval pauses and a step cap."""
from __future__ import annotations

import hashlib
import inspect
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from core.types import RISKS, Ctx

END = "__end__"  # a step may set goto = END to finish the run


@dataclass
class State:
    data: dict[str, Any] = field(default_factory=dict)
    output: str | None = None
    needs_approval: str | None = None  # a step sets this to pause the run
    goto: str | None = None  # a step sets this to jump to a named step


Step = Callable[[State, "StepContext"], State]


@dataclass(frozen=True)
class StepSpec:
    name: str
    fn: Step
    prompt: str | None = None
    allowed_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    fn: Callable[..., Any]
    side_effect: bool = False


def args_hash(tool: str, args: dict) -> str:
    body = json.dumps({"tool": tool, "args": args}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass
class Grant:
    """One-time permission for one exact tool call, given by a human approver."""

    tool: str
    digest: str
    approver: str


class ToolDenied(Exception):
    def __init__(self, tool: str):
        super().__init__(f"tool not allowed: {tool}")
        self.tool = tool


class NeedsApproval(Exception):
    def __init__(self, tool: str, args: dict):
        super().__init__(f"tool needs approval: {tool}")
        self.tool = tool
        self.call_args = args  # not "args": BaseException.args would turn a dict into a tuple of keys


class RunAbort(Exception):
    """Raised inside a run to stop it with a typed result (budget, outage)."""

    def __init__(self, result: Any):
        super().__init__(type(result).__name__)
        self.result = result


class StepContext:
    """What a step may touch: the model, its allowed tools and pack services. Nothing else.

    ``extra`` is merged into the audit record at the end of the request. A service
    (for example RAG) writes there what auditors must see, such as documents consulted.
    """

    def __init__(
        self,
        ctx: Ctx,
        llm: Callable[[str, dict], str],
        tools: dict[str, ToolSpec],
        events: list[dict],
        tool_log: list[dict],
        services: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
        grants: list[Grant] | None = None,
        render: Callable[[str, dict], str] | None = None,
    ):
        self.ctx = ctx
        self._render = render
        self.risk = ctx.request.risk if ctx.request.risk in RISKS else "high"  # unknown means riskiest
        self._llm = llm
        self._tools = tools
        self.events = events
        self.tool_log = tool_log
        self.services = services if services is not None else {}
        self.extra = extra if extra is not None else {}
        self.grants = grants if grants is not None else []
        self.step: StepSpec | None = None

    def service(self, name: str) -> Any:
        try:
            return self.services[name]
        except KeyError:
            raise KeyError(f"service not configured in this pack: {name}") from None

    def raise_risk(self, level: str) -> str:
        """Risk can go up during a run, never down. The router uses the current level."""
        if level not in RISKS:
            raise ValueError(f"unknown risk level: {level!r}")
        if RISKS.index(level) > RISKS.index(self.risk):
            self.events.append({"event": "risk_raised", "from": self.risk, "to": level})
            self.risk = level
        return self.risk

    def render(self, prompt_id: str, **variables: Any) -> str:
        """Fill a prompt file without calling a model (for fixed messages). Recorded in the audit."""
        if self._render is None:
            raise RuntimeError("render is not available here")
        return self._render(prompt_id, variables)

    def llm(self, prompt_id: str | None = None, **variables: Any) -> str:
        pid = prompt_id or (self.step.prompt if self.step else None)
        if not pid:
            raise ValueError("no prompt given and the step has none")
        return self._llm(pid, variables)

    def tool(self, name: str, **args: Any) -> Any:
        allowed = self.step.allowed_tools if self.step else ()
        spec = self._tools.get(name)
        if name not in allowed or spec is None:
            self.tool_log.append({"tool": name, "args": args, "status": "denied"})
            raise ToolDenied(name)
        entry: dict[str, Any] = {"tool": name, "args": args}
        call_args = dict(args)
        if spec.side_effect:
            digest = args_hash(name, args)
            grant = next((g for g in self.grants if g.tool == name and g.digest == digest), None)
            if grant is None:
                self.tool_log.append({**entry, "status": "needs_approval"})
                raise NeedsApproval(name, args)
            self.grants.remove(grant)  # used up: it runs once
            entry["approved_by"] = grant.approver
            if "approved_by" in inspect.signature(spec.fn).parameters:
                call_args["approved_by"] = grant.approver
        result = spec.fn(**call_args)
        self.tool_log.append({**entry, "status": "ok"})
        return result


@dataclass
class RunOutcome:
    status: str  # done | pending | limit | denied
    state: State
    detail: str = ""
    # For a pause: {"kind": "step"|"tool", "step": name, "next_index": int, "tool": name|None, "args": dict|None}
    pause: dict[str, Any] | None = None


def run(
    steps: Sequence[StepSpec], state: State, sctx: StepContext, max_steps: int, start_index: int = 0
) -> RunOutcome:
    index = {s.name: i for i, s in enumerate(steps)}
    i, executed = start_index, 0
    while i < len(steps):
        if executed >= max_steps:
            return RunOutcome("limit", state, f"max_steps={max_steps}")
        step = steps[i]
        executed += 1
        sctx.step = step
        sctx.events.append({"event": "step_start", "step": step.name})
        try:
            new = step.fn(state, sctx)
        except NeedsApproval as e:
            state.needs_approval = f"tool:{e.tool}"
            sctx.events.append({"event": "pause", "step": step.name, "reason": state.needs_approval})
            pause = {"kind": "tool", "step": step.name, "next_index": i, "tool": e.tool, "args": e.call_args}
            return RunOutcome("pending", state, state.needs_approval, pause)
        except ToolDenied as e:
            sctx.events.append({"event": "tool_denied", "step": step.name, "tool": e.tool})
            return RunOutcome("denied", state, e.tool)
        if not isinstance(new, State):
            raise TypeError(f"step {step.name} must return State, got {type(new).__name__}")
        state = new
        sctx.events.append(
            {"event": "state_change", "step": step.name, "keys": sorted(state.data), "has_output": state.output is not None}
        )
        if state.goto and state.goto != END and state.goto not in index:
            raise ValueError(f"step {step.name}: goto unknown step {state.goto!r}")
        nxt = len(steps) if state.goto == END else index[state.goto] if state.goto else i + 1
        if state.needs_approval:
            sctx.events.append({"event": "pause", "step": step.name, "reason": state.needs_approval})
            pause = {"kind": "step", "step": step.name, "next_index": nxt, "tool": None, "args": None}
            return RunOutcome("pending", state, state.needs_approval, pause)
        state.goto = None
        i = nxt
    return RunOutcome("done", state)
