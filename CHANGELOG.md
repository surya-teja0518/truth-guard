# Changelog

Versions follow [semantic versioning](https://semver.org): 0.x may still change the API between minor versions.

## 0.1.0 (2026-12-14)

First release.

- Scoped checks against a fact sheet: every technical **term**, **number** and **link** in a claim must come
  from that scope's facts (catches a real fact moved to the wrong place, inflated numbers, planted links).
- `FactSheet.from_sources({"doc": text, ...})`: check a RAG answer, summary or release note against the
  source documents it was given.
- Links that appear in the facts, or in a scope's `links`, are allowed; any other URL, email or phone number
  is rejected. Digits inside a link are not also reported as numbers.
- `FactSheet.vocabulary`: built-in word lists to watch (`tech`, the default, or `none`).
- `guarded()`: generate, check and retry with one-line feedback, at most `max_retries`, then reject.
- CLI: `truth-guard check FACTS DRAFT` and `truth-guard check-text ANSWER --source DOC`.
- Typed (`py.typed`); published to PyPI from GitHub with trusted publishing (no stored token).
- Extracted from CORTEX, a private job-search agent, where it checks every LLM-tailored resume.
