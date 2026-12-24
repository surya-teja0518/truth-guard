# Changelog

Versions follow [semantic versioning](https://semver.org): 0.x may still change the API between minor versions.

## 0.2.0 (2026-12-24)

- `Violation.start` / `Violation.end`: character offsets of the offending term, number or link inside the checked
  text (also in `--json` output), so a UI can highlight it.
- Numbers compare by value, not spelling: `30 percent` = `30%`, `$1.2M` = `$1.2 million`, `1.2k` = `1,200`
  (magnitudes `k`, `M`, `B`, lakh, crore), `hrs` = `hours`. A claim may drop a currency sign the facts have, but a
  different or added currency is flagged. This can turn some 0.1 flags into passes.
- `strict_numbers` (fact sheet field and `--strict-numbers`): a bare number must appear next to the same noun in the
  facts ("500 users" is flagged when the facts only say "500 requests"). Off by default.
- `flag_unknown_names` (fact sheet field and `--unknown-names`): flags capitalised or tool-like words that appear
  nowhere in the facts, even if they are on no word list. New violation kind `name`. Off by default.
- The built-in `tech` list grew from about 60 to about 150 terms (Informatica, SAP, Salesforce, Git, Talend...). Text
  that passed in 0.1 can now be flagged, and a hand-written fact sheet may need these added to a scope's `terms`.
- A labelled benchmark (`tests/benchmark.yaml`, 110+ cases) runs in the test suite.
- Dates compare by value: `2026-12-14` = `Dec 14, 2026` = `14/12/2026`, and `Jan '23` = `January 2023`. A different date
  is reported once, with the new violation kind `date`. A claim may be vaguer than the facts, never more precise.
- Number words: `forty percent`, `two million` and `seven years` are checked like digits. Words in the facts back
  digits too ("three pipelines" supports "3 pipelines"). Plain "one of the" is left alone.
- Fixed: `2019 - 2023` and `2026-12-14` were reported as phone numbers.
- Fixed: very long unbroken text could take many seconds to check (about 16 s for 40 KB in 0.1).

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
