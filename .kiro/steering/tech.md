# Tech

- Python 3.11+, standard library first. Runtime dependency: `pyyaml` only.
- Dataclasses and `Protocol`s, no base classes, no web framework in `core/`.
- Tests: pytest + Hypothesis. Every safety rule gets a **property test**, not only examples.
- Run tests: `python -m pytest -q`.
- Never put API keys in code, config or tests. Use env vars or a secret manager. `scripts/check_secrets.py` enforces it.
- Audit files are written in binary mode (`ab`) so Windows does not change newlines.
- Keep files small. One module, one control.
