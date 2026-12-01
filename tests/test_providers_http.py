"""OpenAICompatProvider against a tiny local server. No real network, no real key."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from core.providers import ProviderError
from core.providers_http import OpenAICompatProvider


def serve(status=200, payload=None):
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["auth"] = self.headers.get("Authorization")
            seen["ua"] = self.headers.get("User-Agent")
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(payload if payload is not None else {}).encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def make(srv):
    return OpenAICompatProvider("m", "some/model", base_url=f"http://127.0.0.1:{srv.server_port}/v1", api_key_env="TEST_KEY")


def test_ok_reply_and_usage(monkeypatch):
    monkeypatch.setenv("TEST_KEY", "secret-abc")
    srv, seen = serve(200, {"choices": [{"message": {"content": "Hi [S1]."}}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}})
    r = make(srv).complete("hello", 50, 5)
    srv.shutdown()
    assert (r.text, r.tokens_in, r.tokens_out, r.model) == ("Hi [S1].", 7, 3, "m")
    assert seen["auth"] == "Bearer secret-abc" and seen["body"]["model"] == "some/model"
    assert seen["ua"] == "governed-core/0.1"  # Groq's firewall blocks Python's default User-Agent


def test_missing_key_fails_before_any_call(monkeypatch):
    monkeypatch.delenv("TEST_KEY", raising=False)
    with pytest.raises(ProviderError, match="TEST_KEY"):
        OpenAICompatProvider("m", "x", api_key_env="TEST_KEY").complete("hi", 5, 1)


def test_http_error_does_not_leak_key(monkeypatch):
    monkeypatch.setenv("TEST_KEY", "secret-abc")
    srv, _ = serve(429, {"error": "slow down secret-abc"})
    with pytest.raises(ProviderError) as e:
        make(srv).complete("hi", 5, 5)
    srv.shutdown()
    assert "429" in str(e.value) and "secret-abc" not in str(e.value)


def test_bad_shape_is_a_provider_error(monkeypatch):
    monkeypatch.setenv("TEST_KEY", "k")
    srv, _ = serve(200, {"nope": 1})
    with pytest.raises(ProviderError):
        make(srv).complete("hi", 5, 5)
    srv.shutdown()
