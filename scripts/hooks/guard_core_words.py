"""PreToolUse hook: block a write that puts app words into core/ or plugins/.

Kiro sends the tool call as JSON on stdin. Exit 0 lets it run; any other exit code blocks it, and
stderr tells the agent why (see .kiro/hooks/guard-core.json). The same rule is in steering, but a
hook enforces it even when the agent forgets.
"""
from __future__ import annotations

import json
import re
import sys
from typing import Any

PROTECTED = re.compile(r"(^|[\\/])(core|plugins)[\\/][^\\/].*\.py$")
# Letter boundaries, not \b, so identifiers like bank_id or vpnClient are caught too.
DOMAIN = re.compile(
    r"(?<![A-Za-z])(bank|banking|compliance officer|kyc|aml|regulator|vpn|crm|helpdesk|help desk|service desk|"
    r"support lead|it_admin|finance core|exception request|password portal)(?![A-Za-z])",
    re.IGNORECASE,
)
PATH_KEYS = ("path", "file_path", "filePath", "target_file", "file")
TEXT_KEYS = ("text", "content", "newStr", "new_str", "new_string", "file_text", "contents")


def _walk(obj: Any):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def check(event: dict) -> str | None:
    """Return the reason to block, or None."""
    for d in _walk(event):
        path = next((d[k] for k in PATH_KEYS if isinstance(d.get(k), str)), None)
        if not path or not PROTECTED.search(path.replace("\\", "/")):
            continue
        text = "\n".join(d[k] for k in TEXT_KEYS if isinstance(d.get(k), str))
        # Comments and docstrings may explain where domain words belong; code may not use them.
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        m = DOMAIN.search(code)
        if m:
            return (f"Blocked: '{m.group(0)}' is an app word and {path} is core code. "
                    "App words stay in app-*/ (see .kiro/steering/product.md). Put this in the pack, "
                    "or make the core change generic.")
    return None


def main() -> int:
    raw = sys.stdin.read()
    try:
        event = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return 0  # not our business: never block on a hook bug
    reason = check(event)
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
