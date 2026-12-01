"""Shared setup for the support app tests."""
import json
from pathlib import Path

import pytest

from core import Governed, Request, load_pack
from support_app.threads import ThreadStore

APP_DIR = Path(__file__).resolve().parent.parent
PACK_DIR = APP_DIR / "pack"
H = 3600.0


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    """Tools write their files here, never into the repo. No live model in tests."""
    d = tmp_path / "data"
    monkeypatch.setenv("SUPPORT_DATA_DIR", str(d))
    for k in ("SUPPORT_LLM", "SUPPORT_MULTI_QUERY", "SUPPORT_SEMANTIC"):
        monkeypatch.delenv(k, raising=False)
    return d


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now

    def advance(self, hours):
        self.now += hours * H


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make_gov(tmp_path, clock):
    def make(providers=None, pack_mutator=None):
        pack = load_pack(PACK_DIR)
        pack.services["threads"] = ThreadStore(clock)
        if pack_mutator:
            pack_mutator(pack)
        return Governed(pack, audit_path=tmp_path / "audit.jsonl", providers=providers, clock=clock, sleep=lambda s: None)

    return make


@pytest.fixture
def gov(make_gov):
    return make_gov()


class Chat:
    """Talk to the workflow like the server does: one thread, turns stored after each reply."""

    def __init__(self, gov, user="ana", role="employee"):
        self.gov, self.user, self.role = gov, user, role
        self.threads = gov.pack.services["threads"]
        self.tid = self.threads.create(user).id

    def say(self, text):
        r = self.gov.handle(Request(self.user, self.role, text, meta={"thread_id": self.tid}))
        self.threads.add(self.tid, self.user, "user", text)
        data = getattr(r, "data", {}) or {}
        if data.get("kind") == "steps":
            self.threads.add(self.tid, self.user, "assistant", f"Gave {len(data['steps'])} steps.", kind="steps",
                             data={"steps": data["steps"]})
        return r

    def open(self, draft_id):
        return self.gov.handle(Request(self.user, self.role, "Open the ticket draft",
                                       meta={"thread_id": self.tid, "intent": "open_ticket", "draft_id": draft_id}))


def lines(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
