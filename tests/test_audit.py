import tempfile
from pathlib import Path

from hypothesis import given, settings, strategies as st

from core.audit import AuditLog
from core.guardrails import redact_obj


def make(tmp, n=3):
    log = AuditLog(Path(tmp) / "a.jsonl", redact=redact_obj)
    for i in range(n):
        log.write({"request_id": f"r{i}", "user": "u", "input": f"hello {i}", "decision": "answered", "cost": 0.5})
    return log


def test_ok_and_chain(tmp_path):
    log = make(tmp_path)
    assert log.verify().ok and log.verify().records == 3
    recs = log.read()
    assert recs[1]["prev_hash"] == recs[0]["hash"]


def test_reopen_keeps_chain(tmp_path):
    make(tmp_path)
    again = AuditLog(tmp_path / "a.jsonl")
    again.write({"request_id": "r9"})
    assert again.verify().ok


def test_input_is_redacted(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl", redact=redact_obj)
    rec = log.write({"request_id": "r", "input": "mail ana@example.com"})
    assert "ana@example.com" not in rec["input"]


def test_edit_detected(tmp_path):
    log = make(tmp_path)
    p = log.path
    p.write_bytes(p.read_bytes().replace(b"hello 1", b"hello X", 1))
    r = log.verify()
    assert not r.ok and r.broken_at == 1


def test_deleted_line_detected(tmp_path):
    log = make(tmp_path)
    lines = log.path.read_bytes().split(b"\n")
    log.path.write_bytes(b"\n".join([lines[0], lines[2], b""]))
    assert not log.verify().ok


@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_any_byte_change_is_caught(data):
    with tempfile.TemporaryDirectory() as tmp:
        log = make(tmp)
        raw = bytearray(log.path.read_bytes())
        pos = data.draw(st.integers(0, len(raw) - 1))
        new = data.draw(st.integers(0, 255).filter(lambda b: b != raw[pos]))
        raw[pos] = new
        log.path.write_bytes(bytes(raw))
        assert not log.verify().ok
