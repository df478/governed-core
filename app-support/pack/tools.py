"""Tools of the support pack. They write to local files: stand-ins for a ticket system and IAM."""
import json
import time
import uuid

from support_app.tickets import TicketStore, data_dir


def _append(name: str, record: dict) -> None:
    d = data_dir()
    d.mkdir(parents=True, exist_ok=True)
    with open(d / name, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def create_ticket(draft: dict, requester: str, requester_role: str, thread_id: str) -> str:
    """No side effect worth a review: a person opens a ticket for themselves, after confirming it."""
    return TicketStore.add(draft, requester, requester_role, thread_id)["id"]


def grant_access(user: str, system: str, level: str, approved_by: str | None = None) -> str:
    """Side effect. The core runs it only after a support lead approved this exact call."""
    gid = "ACC-" + uuid.uuid4().hex[:6].upper()
    days = 30 if level == "admin" or "production" in system else 180
    _append("access_grants.jsonl", {"id": gid, "user": user, "system": system, "level": level,
                                    "expires_days": days, "approved_by": approved_by, "at": time.time()})
    return f"{gid}: {level} access to {system} for {user}, for {days} days"


def reset_account(target: str, action: str, requester: str, approved_by: str | None = None) -> str:
    """Side effect. The core runs it only after a support lead approved this exact call."""
    rid = "RST-" + uuid.uuid4().hex[:6].upper()
    _append("account_actions.jsonl", {"id": rid, "target": target, "action": action, "requester": requester,
                                      "approved_by": approved_by, "at": time.time()})
    return f"{rid}: {action.replace('_', ' ')} done for {target}"
