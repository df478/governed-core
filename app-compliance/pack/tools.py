"""Tools of the compliance pack. Both only write a line to a local file (a stand-in for a real ticket system)."""
import json
import os
import time
import uuid
from pathlib import Path

DATA_DIR = Path(os.environ.get("COMPLIANCE_DATA_DIR") or Path(__file__).resolve().parent.parent / "data")


def _append(name: str, record: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(DATA_DIR / name, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def open_doc_review(kind: str, role: str, hint: str) -> str:
    """Ask the document owners to check a topic. ``kind``: no_evidence or stale_index."""
    task_id = "DR-" + uuid.uuid4().hex[:8]
    _append("review_tasks.jsonl", {"id": task_id, "kind": kind, "role": role, "hint": hint, "at": time.time()})
    return task_id


def create_exception_request(summary: str, requester_role: str, approved_by: str | None = None) -> str:
    """Side effect. The core runs it only after a person approved this exact call."""
    request_id = "EX-" + uuid.uuid4().hex[:8]
    _append(
        "exception_requests.jsonl",
        {"id": request_id, "summary": summary, "requester_role": requester_role, "approved_by": approved_by, "at": time.time()},
    )
    return request_id
