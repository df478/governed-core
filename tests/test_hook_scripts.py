"""The Kiro hook scripts in scripts/hooks/: they must block what they promise and nothing else."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "scripts" / "hooks" / "guard_core_words.py"


def run_guard(event) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GUARD)], input=json.dumps(event), capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("event", [
    {"tool_name": "fs_write", "tool_input": {"path": "core/router.py", "text": "if role == 'compliance officer': pass"}},
    {"tool_name": "str_replace", "tool_input": {"path": "E:\\x\\plugins\\rag\\store.py", "newStr": "VPN = 1"}},
    {"hook_event_name": "PreToolUse", "tool": {"input": {"file_path": "plugins/cache/__init__.py", "content": "bank_id = 3"}}},
])
def test_blocks_app_words_in_core_code(event):
    r = run_guard(event)
    assert r.returncode != 0 and "app word" in r.stderr


@pytest.mark.parametrize("event", [
    {"tool_name": "fs_write", "tool_input": {"path": "app-support/pack/steps.py", "text": "VPN and CRM are fine here"}},
    {"tool_name": "fs_write", "tool_input": {"path": "core/router.py", "text": "# a bank app puts this in its pack\nx = 1"}},
    {"tool_name": "fs_write", "tool_input": {"path": "core/README.md", "text": "bank"}},  # not code
    {"tool_name": "fs_write", "tool_input": {"path": "core/types.py", "text": "meta: dict"}},
    {},
])
def test_allows_everything_else(event):
    assert run_guard(event).returncode == 0


def test_bad_input_never_blocks():
    r = subprocess.run([sys.executable, str(GUARD)], input="not json", capture_output=True, text=True, timeout=30)
    assert r.returncode == 0


def test_hook_files_are_valid_and_point_at_real_scripts():
    for f in (ROOT / ".kiro" / "hooks").glob("*.json"):
        spec = json.loads(f.read_text(encoding="utf-8"))
        assert spec["version"] == "v1" and spec["hooks"], f.name
        for h in spec["hooks"]:
            assert h["name"] and h["trigger"] and h["action"]["type"] in ("command", "agent"), (f.name, h)
            cmd = h["action"].get("command", "")
            for part in cmd.split():
                if part.endswith(".py"):
                    assert (ROOT / part).exists(), (f.name, part)


def test_agent_files_have_a_header_and_a_prompt():
    for f in (ROOT / ".kiro" / "agents").glob("*.md"):
        text = f.read_text(encoding="utf-8")
        assert text.startswith("---\n") and text.count("---\n") >= 2, f.name
        head, body = text.split("---\n", 2)[1:]
        import yaml

        cfg = yaml.safe_load(head)
        assert cfg["name"] == f.stem and cfg["description"] and cfg["tools"], f.name
        assert len(body.strip()) > 200, f.name


def test_core_and_plugins_hold_no_app_words_today():
    """The template claim, checked: the guard's word list finds nothing in core or plugin code."""
    sys.path.insert(0, str(GUARD.parent))
    import guard_core_words as g

    hits = []
    for p in list((ROOT / "core").rglob("*.py")) + list((ROOT / "plugins").rglob("*.py")):
        code = "\n".join(x for x in p.read_text(encoding="utf-8").splitlines() if not x.lstrip().startswith("#"))
        hits += [f"{p.relative_to(ROOT)}: {m.group(0)}" for m in g.DOMAIN.finditer(code)]
    assert hits == []
