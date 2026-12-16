# Handoff log

Shared state between sessions (cloud, mobile, desktop). Newest entry first. Keep entries short and factual.
Read this at session start. Add an entry at session end. Never put secrets, tokens or personal data here.

## Current state

- **Branch of record:** `main` (feature work happens on `claude/*` branches)
- **Open work:** none yet
- **Blocked / waiting on:** nothing
- **Next step:** none yet

## Entry template

```
### YYYY-MM-DD HH:MM UTC | <cloud|mobile|desktop> | branch `<name>`
- Done: <what changed, with file paths>
- State: <tests passing? uncommitted work? pushed?>
- Next: <the single most useful next step>
- Watch out: <gotchas, decisions pending, things not to redo>
```

## Log

### 2026-12-16 | cloud | branch `claude/quirky-bohr-buth2d`
- Done: added `ROADMAP.md` (step 0 publish checklist, versions 0.2 to 0.6, then 1.0). Read-only summary of the
  library given to Surya earlier.
- State: docs only, no code change. Tests not re-run.
- Next: Surya to do the Step 0 publish checklist (PyPI trusted publishing is configured outside the repo and was
  not verified); then open GitHub issues for the 0.2 items.
- Watch out: no `v0.1.0` tag or GitHub release existed when checked, so 0.1.0 is probably not on PyPI yet.

### 2026-12-16 | cloud | branch `claude/quirky-bohr-buth2d`
- Done: created cloud environment `truth-guard` (limited network, no secrets or variables). Its setup script makes
  a `.venv` and runs `pip install -e ".[dev]"`. Added `CLAUDE.md` and this log.
- State: 31 tests pass, ruff clean at the time of writing. The setup script has not yet been proven on a fresh
  container.
- Next: start a fresh session on the `truth-guard` environment and confirm `.venv` exists; then merge this branch
  to `main` so every session sees the log.
- Watch out: the log only syncs through git. A session on another branch sees the log version on that branch.
