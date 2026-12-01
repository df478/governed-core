"""A provider for any OpenAI-compatible chat endpoint (Hugging Face router, OpenAI, Ollama, vLLM).

No extra packages: it uses the standard library. The key is read from an environment variable
at call time, so it never sits in a config file or a log.
"""
from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request

from core.providers import ProviderError, ProviderTimeout
from core.types import Response

HF_BASE_URL = "https://router.huggingface.co/v1"


class OpenAICompatProvider:
    def __init__(self, name: str, model: str, base_url: str = HF_BASE_URL, api_key_env: str = "HF_TOKEN",
                 temperature: float = 0.0):
        self.name = name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.temperature = temperature

    def complete(self, prompt: str, max_tokens: int, timeout_s: float) -> Response:
        key = os.environ.get(self.api_key_env, "")
        if not key:
            raise ProviderError(f"{self.name}: environment variable {self.api_key_env} is not set")
        body = json.dumps({
            "model": self.model, "max_tokens": max_tokens, "temperature": self.temperature,
            "messages": [{"role": "user", "content": prompt}],
        }).encode()
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=body, method="POST",
            # Own User-Agent: some hosts (Groq's firewall) answer 403 to Python's default one.
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                     "User-Agent": "governed-core/0.1"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as r:  # noqa: S310 (fixed https base url)
                data = json.loads(r.read())
        except (TimeoutError, socket.timeout) as e:
            raise ProviderTimeout(f"{self.name}: timed out after {timeout_s}s") from e
        except urllib.error.HTTPError as e:
            raise ProviderError(f"{self.name}: HTTP {e.code} {e.reason}") from e  # never echo the body or headers
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise ProviderError(f"{self.name}: {type(e).__name__}") from e
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"{self.name}: unexpected reply shape") from e
        usage = data.get("usage") or {}
        return Response(
            text=text,
            tokens_in=int(usage.get("prompt_tokens") or max(1, len(prompt) // 4)),
            tokens_out=int(usage.get("completion_tokens") or max(1, len(text) // 4)),
            model=self.name,
        )
