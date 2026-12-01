"""Load and validate a pack: the only thing an app adds to the core."""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

from core.guardrails import Check, build_checks
from core.prompts import PromptCatalog, PromptError
from core.types import RISKS
from core.workflow import StepSpec, ToolSpec


class PackError(Exception):
    pass


def resolve(root: Path, dotted: str) -> Any:
    """``steps.answer`` -> function ``answer`` in ``<root>/steps.py`` (or an installed module)."""
    mod, _, attr = dotted.rpartition(".")
    if not mod or not attr:
        raise PackError(f"{dotted!r}: use the form module.name")
    file = root / (mod.replace(".", "/") + ".py")
    try:
        if file.exists():
            uid = hashlib.sha1(str(file.resolve()).encode()).hexdigest()[:10]
            spec = importlib.util.spec_from_file_location(f"pack_{uid}_{mod}", file)
            module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
            spec.loader.exec_module(module)  # type: ignore[union-attr]
        else:
            module = importlib.import_module(mod)
        return getattr(module, attr)
    except PackError:
        raise
    except Exception as e:
        raise PackError(f"{dotted!r}: cannot load ({type(e).__name__}: {e})") from e


@dataclass
class Pack:
    root: Path
    config: dict[str, Any]
    name: str
    approved_models: list[str]
    routing: dict[str, str]
    fallback: list[str]
    prices: dict[str, dict[str, float]]
    prompts: PromptCatalog
    steps: list[StepSpec]
    tools: dict[str, ToolSpec]
    checks_in: list[Check]
    checks_out: list[Check]
    providers: dict[str, dict[str, Any]] = field(default_factory=dict)
    services: dict[str, Any] = field(default_factory=dict)  # plugins, e.g. "rag"

    def get(self, *keys: str, default: Any = None) -> Any:
        cur: Any = self.config
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur


def _need(cfg: dict, where: str, key: str, typ: type | tuple) -> Any:
    if key not in cfg:
        raise PackError(f"{where}: missing '{key}'")
    if not isinstance(cfg[key], typ):
        raise PackError(f"{where}: '{key}' has the wrong type")
    return cfg[key]


def load_pack(path: str | Path) -> Pack:
    root = Path(path)
    file = root / "config.yaml"
    if not file.exists():
        raise PackError(f"{file}: not found")
    try:
        cfg = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise PackError(f"{file}: bad YAML: {e}") from e
    if not isinstance(cfg, dict):
        raise PackError(f"{file}: must be a mapping")
    w = str(file)

    name = str(_need(cfg, w, "name", str))
    approved = list(_need(cfg, w, "approved_models", list))
    routing = dict(_need(cfg, w, "routing", dict))
    fallback = list(cfg.get("fallback", []))
    prices = dict(_need(cfg, w, "prices", dict))
    budget = _need(cfg, w, "budget", dict)
    for k in ("monthly_usd", "per_user_usd", "rate_per_min"):
        _need(budget, f"{w}: budget", k, (int, float))
    wf = _need(cfg, w, "workflow", dict)
    steps_cfg = _need(wf, f"{w}: workflow", "steps", list)

    if not approved:
        raise PackError(f"{w}: approved_models is empty")
    for risk, model in routing.items():
        if risk not in RISKS:
            raise PackError(f"{w}: routing.{risk}: risk must be one of {RISKS}")
        if model not in approved:
            raise PackError(f"{w}: routing.{risk}: '{model}' is not in approved_models")
    for risk in RISKS:
        if risk not in routing:
            raise PackError(f"{w}: routing.{risk}: missing")
    for m in fallback:
        if m not in approved:
            raise PackError(f"{w}: fallback: '{m}' is not in approved_models")
    for m in approved:
        p = prices.get(m)
        if not isinstance(p, dict) or "in" not in p or "out" not in p:
            raise PackError(f"{w}: prices.{m}: needs 'in' and 'out'")

    prompts = PromptCatalog.load(root / "prompts")

    tools: dict[str, ToolSpec] = {}
    for tname, t in (cfg.get("tools") or {}).items():
        if not isinstance(t, dict) or "fn" not in t:
            raise PackError(f"{w}: tools.{tname}: needs 'fn'")
        tools[tname] = ToolSpec(tname, resolve(root, t["fn"]), bool(t.get("side_effect", False)))

    steps: list[StepSpec] = []
    seen: set[str] = set()
    for i, s in enumerate(steps_cfg):
        where = f"{w}: workflow.steps[{i}]"
        if not isinstance(s, dict):
            raise PackError(f"{where}: must be a mapping")
        sname = str(_need(s, where, "name", str))
        if sname in seen:
            raise PackError(f"{where}: duplicate step name '{sname}'")
        seen.add(sname)
        fn = resolve(root, str(_need(s, where, "fn", str)))
        prompt = s.get("prompt")
        if prompt is not None and prompt not in prompts:
            raise PackError(f"{where}: prompt '{prompt}' does not exist in prompts/")
        allowed = tuple(s.get("allowed_tools", []))
        for t in allowed:
            if t not in tools:
                raise PackError(f"{where}: allowed_tools has unknown tool '{t}'")
        steps.append(StepSpec(sname, fn, prompt, allowed))
    if not steps:
        raise PackError(f"{w}: workflow.steps is empty")

    gr = cfg.get("guardrails") or {}
    resolver: Callable[[str], Any] = lambda dotted: resolve(root, dotted)
    try:
        checks_in = build_checks(gr.get("input", []), gr, resolver)
        checks_out = build_checks(gr.get("output", []), gr, resolver)
    except KeyError as e:
        raise PackError(f"{w}: guardrails: {e.args[0]}") from e

    services: dict[str, Any] = {}
    if "rag" in cfg:
        from plugins.rag import RagConfigError, build_rag  # optional plugin, loaded only when asked

        try:
            services["rag"] = build_rag(cfg["rag"], root, lambda dotted: resolve(root, dotted))
        except RagConfigError as e:
            raise PackError(f"{w}: rag: {e}") from e

    if "cache" in cfg:
        from plugins.cache import CacheConfigError, build_cache  # optional plugin, loaded only when asked

        try:
            services["cache"] = build_cache(cfg["cache"], lambda dotted: resolve(root, dotted), services.get("rag"))
        except CacheConfigError as e:
            raise PackError(f"{w}: cache: {e}") from e

    if "hitl" in cfg:
        from plugins.hitl import HitlConfigError, build_hitl  # optional plugin, loaded only when asked

        try:
            services["hitl"] = build_hitl(cfg["hitl"], root, lambda dotted: resolve(root, dotted))
        except HitlConfigError as e:
            raise PackError(f"{w}: hitl: {e}") from e

    return Pack(
        root=root,
        config=cfg,
        name=name,
        approved_models=approved,
        routing=routing,
        fallback=fallback,
        prices={m: {"in": float(prices[m]["in"]), "out": float(prices[m]["out"])} for m in approved},
        prompts=prompts,
        steps=steps,
        tools=tools,
        checks_in=checks_in,
        checks_out=checks_out,
        providers=dict(cfg.get("providers") or {}),
        services=services,
    )
