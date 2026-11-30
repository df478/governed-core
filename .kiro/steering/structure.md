# Structure

```
core/        the six controls + app.py (the one request path) + pack.py (loader)
packs/       one folder per app; `example/` is the test pack
tests/       one test file per core module, plus test_app.py end to end
scripts/     repo checks (secret scan)
.kiro/       specs, steering, hooks: required in the repo
```

- Specs live in `.kiro/specs/<name>/{requirements,design,tasks}.md`. Change the spec first, then the code.
- A new control or plugin gets its own spec folder.
- Packs import from `core` only through `core.workflow` (`State`, `StepContext`). Packs never reach into `core.app` internals.
