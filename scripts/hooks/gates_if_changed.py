"""Stop hook: if this turn left uncommitted changes in an app (or the core), run that app's gates.

Exit 0 with a short summary when everything passes (it is added to the agent's context). Exit 1
with the failures on stderr when a gate fails, so the agent fixes it before reporting "done".
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
APPS = [p.name for p in ROOT.glob("app-*") if (p / "evals" / "run_evals.py").exists()]


def changed() -> list[str]:
    try:
        out = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [line[3:].strip().replace("\\", "/") for line in out.splitlines() if len(line) > 3]


def main() -> int:
    files = changed()
    shared = any(f.startswith(("core/", "plugins/")) for f in files)
    apps = [a for a in APPS if shared or any(f.startswith(a + "/") for f in files)]
    if not apps:
        return 0
    failed, lines = [], []
    for app in apps:
        r = subprocess.run([sys.executable, f"{app}/evals/run_evals.py"], cwd=ROOT, capture_output=True, text=True, timeout=280)
        last = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
        lines.append(f"{app}: {last}")
        if r.returncode != 0:
            failed.append(f"{app} gates failed:\n" + "\n".join(r.stdout.strip().splitlines()[-12:]))
    if failed:
        print("\n\n".join(failed), file=sys.stderr)
        return 1
    print("Release gates: " + "; ".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
