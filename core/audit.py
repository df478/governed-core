"""R4: append-only JSONL log with a hash chain.

Each line is the canonical JSON of a record. The record holds ``prev_hash`` and
``hash`` (SHA-256 of the record without ``hash``). There is no edit or delete call.
"""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

GENESIS = "0" * 64
# Fields that may hold user text. Only these go through the redactor.
REDACT_KEYS = ("input", "output", "steps", "tools")


def _canonical(record: dict) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def _digest(record: dict) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    records: int = 0
    broken_at: int | None = None  # 0-based line index of the first bad record
    reason: str = ""


class AuditLog:
    def __init__(self, path: str | Path, redact: Callable[[Any], Any] | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.redact = redact
        self._lock = threading.Lock()
        self._last = self._read_last_hash()

    def _read_last_hash(self) -> str:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return GENESIS
        last = self.path.read_bytes().rstrip(b"\n").rsplit(b"\n", 1)[-1]
        try:
            return json.loads(last)["hash"]
        except Exception:
            return GENESIS  # a damaged tail is reported by verify(), not hidden here

    def write(self, record: dict) -> dict:
        rec = dict(record)
        if self.redact:
            for k in REDACT_KEYS:
                if k in rec:
                    rec[k] = self.redact(rec[k])
        with self._lock:
            rec["prev_hash"] = self._last
            rec.pop("hash", None)
            rec["hash"] = _digest(rec)
            line = (_canonical(rec) + "\n").encode("utf-8")
            with open(self.path, "ab") as f:  # binary: no newline translation on Windows
                f.write(line)
                f.flush()
            self._last = rec["hash"]
        return rec

    def verify(self) -> VerifyResult:
        if not self.path.exists():
            return VerifyResult(True, 0)
        raw = self.path.read_bytes()
        if not raw:
            return VerifyResult(True, 0)
        if not raw.endswith(b"\n"):
            return VerifyResult(False, 0, raw.count(b"\n"), "file does not end with a newline")
        prev = GENESIS
        lines = raw[:-1].split(b"\n")
        for i, line in enumerate(lines):
            try:
                text = line.decode("utf-8")
                rec = json.loads(text)
            except (UnicodeDecodeError, ValueError):
                return VerifyResult(False, i, i, "line is not valid JSON")
            if not isinstance(rec, dict):
                return VerifyResult(False, i, i, "line is not a record")
            if _canonical(rec) != text:
                return VerifyResult(False, i, i, "line is not in canonical form")
            if rec.get("prev_hash") != prev:
                return VerifyResult(False, i, i, "chain link broken")
            if rec.get("hash") != _digest(rec):
                return VerifyResult(False, i, i, "hash mismatch")
            prev = rec["hash"]
        return VerifyResult(True, len(lines))

    def read(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(l) for l in self.path.read_text(encoding="utf-8").splitlines() if l]
