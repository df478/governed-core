"""Local meaning models (sentence-transformers). Optional: ``pip install -e ".[semantic]"``.

They run on this computer: no key, no network after the first download.

    rag:
      embedder: plugins.rag.st_models.MiniLMEmbedder     # meaning search (multilingual)
      reranker: plugins.rag.st_models.CrossEncoderReranker
      min_similarity: 0.5                                 # a hit may pass on meaning alone

The model names can be changed with RAG_EMBED_MODEL and RAG_RERANK_MODEL. A model loads on
first use and is shared by every instance in the process.
"""
from __future__ import annotations

import os
import threading
from typing import Any, Sequence

from plugins.rag.types import Hit

DEFAULT_EMBED = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_RERANK = "cross-encoder/ms-marco-MiniLM-L-6-v2"

_models: dict[tuple[str, str], Any] = {}
_lock = threading.Lock()


def _load(kind: str, name: str) -> Any:
    with _lock:
        if (kind, name) not in _models:
            try:
                import sentence_transformers as st
            except ImportError as e:  # pragma: no cover - depends on the install
                raise RuntimeError('meaning models need: pip install -e ".[semantic]"') from e
            _models[(kind, name)] = st.SentenceTransformer(name) if kind == "embed" else st.CrossEncoder(name)
        return _models[(kind, name)]


class MiniLMEmbedder:
    """Sentence embeddings, unit length, so cosine = dot product."""

    def __init__(self, model: str | None = None):
        self.model_name = model or os.environ.get("RAG_EMBED_MODEL", DEFAULT_EMBED)
        self._dim: int | None = None

    @property
    def dim(self) -> int:
        if self._dim is None:
            self._dim = int(_load("embed", self.model_name).get_sentence_embedding_dimension())
        return self._dim

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vecs = _load("embed", self.model_name).encode(list(texts), normalize_embeddings=True, show_progress_bar=False)
        return [[float(x) for x in v] for v in vecs]


class CrossEncoderReranker:
    """Reads the question and each chunk together and reorders the hits. It never adds or drops one,
    and it keeps each hit's fused score, so the evidence thresholds mean the same as before."""

    def __init__(self, model: str | None = None):
        self.model_name = model or os.environ.get("RAG_RERANK_MODEL", DEFAULT_RERANK)

    def rerank(self, query: str, hits: list[Hit]) -> list[Hit]:
        if len(hits) < 2:
            return list(hits)
        scores = _load("rerank", self.model_name).predict([(query, h.chunk.search_text) for h in hits], show_progress_bar=False)
        order = sorted(range(len(hits)), key=lambda i: (-float(scores[i]), i))
        return [hits[i] for i in order]
