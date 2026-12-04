"""Which model answers. Shared by the server and the eval scripts.

COMPLIANCE_LLM unset  -> extractive demo model, no keys, no network.
COMPLIANCE_LLM=groq   -> Groq free tier, needs GROQ_API_KEY.
COMPLIANCE_LLM=hf     -> Hugging Face router, needs HF_TOKEN.

COMPLIANCE_MULTI_QUERY=N asks the model for N rewrites of each question before the search.
It defaults to 3 with a live model and 0 with the demo model (which cannot rewrite).
The key always stays in the environment, never in a file.
"""
from __future__ import annotations

import os
from typing import Any

LIVE = {  # name -> (label, base_url, key variable, small model, big model)
    "groq": ("Groq (free tier)", "https://api.groq.com/openai/v1", "GROQ_API_KEY",
             "openai/gpt-oss-20b", "openai/gpt-oss-120b"),  # llama-3.1-8b-instant retired 2026-08-16
    "hf": ("Hugging Face", "https://router.huggingface.co/v1", "HF_TOKEN",
           "meta-llama/Llama-3.1-8B-Instruct", "meta-llama/Llama-3.3-70B-Instruct"),
}
DEMO_LABEL = "extractive demo model (no keys)"


def choice() -> str:
    c = os.environ.get("COMPLIANCE_LLM", "").strip().lower()
    if c and c not in LIVE:
        raise SystemExit(f"COMPLIANCE_LLM must be one of: {', '.join(LIVE)} (got {c!r})")
    return c


def apply(pack: Any) -> str:
    """Point the pack's two model names at the chosen live model. Returns a label for the page."""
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
    raw = os.environ.get("COMPLIANCE_MULTI_QUERY")
    if raw is None:
        return 3 if choice() else 0
    try:
        return max(0, min(5, int(raw)))
    except ValueError:
        return 0


# -- meaning search (local models) -------------------------------------------------------------
# COMPLIANCE_SEMANTIC=1 swaps the word matcher for local meaning models. Needs
# pip install -e ".[semantic]" in the core folder. The first start downloads about 560 MB.
SEMANTIC_RAG = {
    "embedder": "plugins.rag.st_models.MiniLMEmbedder",
    "reranker": "plugins.rag.st_models.CrossEncoderReranker",
    # Set by the release gates (evals/run_evals.py), not by eye. On this corpus a related but WRONG
    # document scores up to 0.59 (for example the data rule when the KYC procedure is hidden from
    # the role). 0.55 failed the abstain gate, 0.60 passed, 0.65 keeps a margin. Questions in another
    # language often score lower; with a live model, multi-query rewrites them in English first.
    "min_similarity": 0.65,
}


def semantic() -> bool:
    return os.environ.get("COMPLIANCE_SEMANTIC", "").strip().lower() in ("1", "true", "yes", "on")


def apply_semantic(pack: Any) -> bool:
    """Rebuild the RAG service (and the cache that shares its embedder) with meaning models."""
    if not semantic() or "rag" not in pack.config:
        return False
    from core.pack import resolve
    from plugins.cache import build_cache
    from plugins.rag import build_rag

    resolver = lambda dotted: resolve(pack.root, dotted)
    pack.config["rag"] = {**pack.config["rag"], **SEMANTIC_RAG}
    if os.environ.get("RAG_MIN_SIMILARITY"):
        pack.config["rag"]["min_similarity"] = float(os.environ["RAG_MIN_SIMILARITY"])
    pack.services["rag"] = build_rag(pack.config["rag"], pack.root, resolver)
    if "cache" in pack.config:
        pack.services["cache"] = build_cache(pack.config["cache"], resolver, pack.services["rag"])
    return True
