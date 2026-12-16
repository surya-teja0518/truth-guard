# truth-guard: session instructions

## Handoff log (read this first)

At the start of every session, read `HANDOFF.md` before doing anything else. It is the shared log between
cloud, mobile and desktop sessions. Before it, run `git fetch origin` and check whether a newer copy exists on
`origin/main` or on the branch you are told to work on (`git log -3 origin/main -- HANDOFF.md`). If so, merge
or read that copy first.

At the end of every session (or before a long pause), add a new entry at the top of the log in `HANDOFF.md`,
commit it and push it. Do this even if the session did little: a one-line "nothing changed" entry is still useful.

## Project

Pure-Python package, no network calls, no secrets. Setup, checks and CI commands:

```bash
pip install -e ".[dev]"
pytest -q && ruff check src tests examples && ruff format --check src tests examples
```
