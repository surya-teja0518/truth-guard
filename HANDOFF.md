# Handoff log

Build state shared between sessions (cloud, mobile, desktop). This repo is public, so keep entries technical
and short: what changed, test state, next technical step. Never put secrets, tokens, personal details,
business or content plans here; those belong in a private place. Newest entry first.

## Current state

- **Branch of record:** `main` (feature work happens on `claude/*` branches)
- **Version:** 0.1.0 (see `CHANGELOG.md`); plan in `ROADMAP.md`
- **Tests:** `pytest -q` and `ruff check src tests examples` pass
- **Next step:** release 0.1.0, then start 0.2 (see `ROADMAP.md`)

## Entry template

```
### YYYY-MM-DD | <cloud|mobile|desktop> | branch `<name>`
- Done: <what changed, with file paths>
- State: <tests passing? pushed?>
- Next: <the single most useful next step>
```

## Log

### 2026-12-17 | cloud | branch `claude/quirky-bohr-buth2d`
- Done: reworded the "Where it comes from" and "AI assistance" sections in `README.md`.
- State: docs only, no library code changed.
- Next: finish any other README trimming, create the `pypi` environment, publish the 0.1.0 GitHub release.

### 2026-12-17 | cloud | branch `claude/quirky-bohr-buth2d`
- Done: added an "AI assistance" note to `README.md`.
- State: docs only, no library code changed.
- Next: publish the 0.1.0 GitHub release, then begin 0.2.

### 2026-12-16 | desktop | branch `docs/roadmap-pypi-env`
- Done: ticked "Create the `pypi` environment" in `ROADMAP.md` (it exists: required reviewer, `v*` tags only).
- State: docs only.
- Next: trusted publisher on pypi.org, then the `v0.1.0` release.

### 2026-12-16 | cloud | branch `claude/quirky-bohr-buth2d`
- Done: added `CLAUDE.md` and this log; added `ROADMAP.md` (0.2 to 1.0, features only).
- State: docs only, no library code changed. 31 tests passed at last run.
- Next: publish the 0.1.0 GitHub release, then begin 0.2.
