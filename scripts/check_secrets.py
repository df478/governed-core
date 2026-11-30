"""Exit 1 if a tracked-looking file holds something that looks like a real API key."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {".venv", ".git", ".hypothesis", ".pytest_cache", "__pycache__", "audit"}
PATTERNS = {
    "aws access key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "openai key": re.compile(r"sk-[A-Za-z0-9]{20,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}

bad = []
for f in ROOT.rglob("*"):
    if not f.is_file() or SKIP & set(f.relative_to(ROOT).parts) or f.suffix in {".pyc", ".jsonl"}:
        continue
    if f.name.startswith(".env"):
        bad.append((f, ".env file must not be in the repo"))
        continue
    try:
        text = f.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        continue
    for label, rx in PATTERNS.items():
        if rx.search(text):
            bad.append((f, label))

for f, why in bad:
    print(f"SECRET? {f.relative_to(ROOT)}: {why}")
sys.exit(1 if bad else 0)
