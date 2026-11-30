"""R1: one interface for every LLM."""
from __future__ import annotations

from typing import Protocol

from core.types import Response


class ProviderError(Exception):
    pass


class ProviderTimeout(ProviderError):
    pass


class Provider(Protocol):
    name: str

    def complete(self, prompt: str, max_tokens: int, timeout_s: float) -> Response: ...


class FakeProvider:
    """Deterministic, no network. Can be told to fail so fallback is testable."""

    def __init__(
        self,
        name: str,
        fail_times: int = 0,
        always_fail: bool = False,
        timeout: bool = False,
        reply: str | None = None,
    ):
        self.name = name
        self.fail_times = fail_times
        self.always_fail = always_fail
        self.timeout = timeout
        self.reply = reply
        self.calls = 0

    def complete(self, prompt: str, max_tokens: int, timeout_s: float) -> Response:
        self.calls += 1
        if self.timeout:
            raise ProviderTimeout(f"{self.name}: timed out after {timeout_s}s")
        if self.always_fail or self.calls <= self.fail_times:
            raise ProviderError(f"{self.name}: simulated failure")
        text = self.reply if self.reply is not None else f"[{self.name}] " + prompt[-120:]
        text = text[: max(1, max_tokens) * 4]
        return Response(
            text=text,
            tokens_in=max(1, len(prompt) // 4),
            tokens_out=max(1, len(text) // 4),
            model=self.name,
        )


class BedrockProvider:
    """AWS Bedrock via the Converse API. Needs ``pip install boto3``.

    Untested against the real service in this repo: the tests use FakeProvider.
    """

    def __init__(self, name: str, model_id: str, region: str = "us-east-1"):
        self.name = name
        self.model_id = model_id
        self.region = region

    def complete(self, prompt: str, max_tokens: int, timeout_s: float) -> Response:
        try:
            import boto3
            from botocore.config import Config
            from botocore.exceptions import ReadTimeoutError
        except ImportError as e:  # pragma: no cover
            raise ProviderError("boto3 is not installed") from e
        client = boto3.client(
            "bedrock-runtime",
            region_name=self.region,
            config=Config(read_timeout=timeout_s, retries={"max_attempts": 1}),
        )
        try:
            out = client.converse(
                modelId=self.model_id,
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": max_tokens},
            )
        except ReadTimeoutError as e:  # pragma: no cover
            raise ProviderTimeout(str(e)) from e
        except Exception as e:  # pragma: no cover
            raise ProviderError(str(e)) from e
        text = out["output"]["message"]["content"][0]["text"]
        usage = out.get("usage", {})
        return Response(
            text=text,
            tokens_in=int(usage.get("inputTokens", 0)),
            tokens_out=int(usage.get("outputTokens", 0)),
            model=self.name,
        )
