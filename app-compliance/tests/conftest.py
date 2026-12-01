"""Shared setup for the compliance app tests."""
import json
from pathlib import Path

import pytest

from core import Governed, load_pack

APP_DIR = Path(__file__).resolve().parent.parent
PACK_DIR = APP_DIR / "pack"
H = 3600.0


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    """Tools write their files here, never into the repo."""
    d = tmp_path / "data"
    monkeypatch.setenv("COMPLIANCE_DATA_DIR", str(d))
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
        if pack_mutator:
            pack_mutator(pack)
        return Governed(pack, audit_path=tmp_path / "audit.jsonl", providers=providers, clock=clock, sleep=lambda s: None)

    return make


@pytest.fixture
def gov(make_gov):
    return make_gov()


def lines(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
