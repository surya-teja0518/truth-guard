# Changelog

Versions follow [semantic versioning](https://semver.org): 0.x may still change the API between minor versions.

## 0.2.0 (2026-12-14)

- **Check text against source documents**: `FactSheet.from_sources({"doc": text, ...})` makes one scope per source,
  so a RAG answer, a summary or a release note may only use terms, numbers and links its sources contain.
- **CLI `truth-guard check-text ANSWER --source DOC [--source ...]`** for plain text (`-` reads stdin).
- **Links that appear in the facts are allowed**, as are links listed in a scope's new `links` field. Any other URL,
  email or phone number is still rejected. A fact sheet without links behaves exactly as in 0.1.
- **Vocabularies**: `FactSheet.vocabulary` picks the built-in word lists to watch (`tech`, the default, or `none`
  to watch only your own `extra_terms` and scope terms).
- Digits inside a link are no longer also reported as loose numbers.
- Messages for scope `*` now say "not in the facts".
- Ships `py.typed`; published to PyPI from GitHub with trusted publishing (no stored token).

## 0.1.0 (2026-12-13)

- First release, extracted from CORTEX: scoped term / number / link checks against a fact sheet, `guarded()`
  generate, check and retry loop, `truth-guard check` CLI.
