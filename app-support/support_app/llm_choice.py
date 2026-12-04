"""Which model answers and how documents are found. Same switches as app 1, own names.

SUPPORT_LLM unset  -> extractive demo model, no keys, no network.
SUPPORT_LLM=groq   -> Groq free tier, needs GROQ_API_KEY.
SUPPORT_LLM=hf     -> Hugging Face router, needs HF_TOKEN.
SUPPORT_MULTI_QUERY=N   rewrites per question (default 3 with a live model, 0 with the demo).
SUPPORT_SEMANTIC=1      local meaning search (pip install -e ".[semantic]" in the core folder).
"""
from __future__ import annotations

import os
from typing import Any

LIVE = {  # name -> (label, base_url, key variable, small model, big model)
    "groq": ("Groq (free tier)", "https://api.groq.com/openai/v1", "GROQ_API_KEY",
             "openai/gpt-oss-20b", "openai/gpt-oss-120b"),
    "hf": ("Hugging Face", "https://router.huggingface.co/v1", "HF_TOKEN",
           "meta-llama/Llama-3.1-8B-Instruct", "meta-llama/Llama-3.3-70B-Instruct"),
}
DEMO_LABEL = "extractive demo model (no keys)"
SEMANTIC_RAG = {
    "embedder": "plugins.rag.st_models.MiniLMEmbedder",
    "reranker": "plugins.rag.st_models.CrossEncoderReranker",
    "min_similarity": 0.65,  # same value app 1's release gates chose; this app's gates check it again
}


def choice() -> str:
    c = os.environ.get("SUPPORT_LLM", "").strip().lower()
    if c and c not in LIVE:
        raise SystemExit(f"SUPPORT_LLM must be one of: {', '.join(LIVE)} (got {c!r})")
    return c


def apply(pack: Any) -> str:
    c = choice()
    if not c:
        return DEMO_LABEL
    label, base_url, key_env, small, big = LIVE[c]
    small = os.environ.get("LLM_MODEL_SMALL", small)
    big = os.environ.get("LLM_MODEL_BIG", big)
    for name, model in (("claude-haiku", small), ("claude-sonnet", big)):
        pack.providers[name] = {"type": "core.providers_http.OpenAICompatProvider", "model": model,
                                "base_url": base_url, "api_key_env": key_env}
    out = f"live model: {label}"
    if not os.environ.get(key_env):
        out += f" (WARNING: {key_env} is not set)"
    return out


def model_names(pack: Any) -> dict[str, str]:
    """Slot name -> the real model behind it, for the page. Empty with the demo model."""
    return {slot: p["model"] for slot, p in pack.providers.items() if isinstance(p, dict) and p.get("model")}


def multi_query() -> int:
    raw = os.environ.get("SUPPORT_MULTI_QUERY")
    if raw is None:
        return 3 if choice() else 0
    try:
        return max(0, min(5, int(raw)))
    except ValueError:
        return 0


def semantic() -> bool:
    return os.environ.get("SUPPORT_SEMANTIC", "").strip().lower() in ("1", "true", "yes", "on")


def apply_semantic(pack: Any) -> bool:
    if not semantic() or "rag" not in pack.config:
        return False
    from core.pack import resolve
    from plugins.cache import build_cache
    from plugins.rag import build_rag

    resolver = lambda dotted: resolve(pack.root, dotted)
    pack.config["rag"] = {**pack.config["rag"], **SEMANTIC_RAG}
    pack.services["rag"] = build_rag(pack.config["rag"], pack.root, resolver)
    if "cache" in pack.config:
        pack.services["cache"] = build_cache(pack.config["cache"], resolver, pack.services["rag"])
    return True
