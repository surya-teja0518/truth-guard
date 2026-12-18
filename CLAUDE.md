# truth-guard: session instructions

This repo is public. Never put secrets, personal details, or business or content plans in any file here.

## Handoff log

Session notes, the roadmap and the handoff log are kept in a separate private repo, `truth-guard-private`
(`HANDOFF.md` and `ROADMAP.md`). If it is attached to the session, read its `HANDOFF.md` before doing anything
else, and add an entry there at the end of the session. If it is not attached, say so and carry on; do not
recreate those files in this repo.

## Project

Pure-Python package, no network calls, no secrets. Setup, checks and CI commands:

```bash
pip install -e ".[dev]"
pytest -q && ruff check src tests examples && ruff format --check src tests examples
```
