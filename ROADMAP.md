# Roadmap

Plan for the next five releases after 0.1.0, then 1.0. Each release has one theme, a list of changes, a
"done when" test, and a content hook (something worth writing or posting about). Dates are targets, not promises.
Cadence: one minor release about every 4 to 6 weeks, patch releases as needed.

## Principles (these decide what gets rejected)

1. **Deterministic by default.** Same input, same verdict. No network or model call in the core, ever.
2. **Light dependencies.** The core keeps `pydantic` and `pyyaml` only. Integrations are optional extras.
3. **No silent breakage.** Anything that changes verdicts or the API is in the changelog, and removed features
   are deprecated for one minor release first.
4. **Every false negative is a test.** A bug report becomes a failing test, then a fix.

## Step 0: ship 0.1.0 (before anything else)

- [ ] Configure trusted publishing on pypi.org (project `truth-guard`, workflow `release.yml`, environment `pypi`).
- [ ] Create the `pypi` environment in the GitHub repo settings.
- [ ] Publish a GitHub release tagged `v0.1.0`; confirm `pip install truth-guard` works in a clean venv.
- [ ] Add badges (PyPI, tests, Python versions) to the README and open issues for each item below.

## 0.2: Sharper matching (close the known limits)

Theme: fewer false passes. This is the release that makes the tool trustworthy, so it goes first.

- Number context: a number must match near the same noun or unit ("500 users" no longer passes on an unrelated 500).
  Opt-in at first (`strict_numbers`), default in 1.0.
- Better normalisation: `30 percent` = `30%`, `$1.2M` = `1,200,000`, `1.2k`, number words ("thirty"), currency
  symbols, and dates ("Dec 14", "2026-12-14").
- Violations carry character offsets and the matched text, so tools can highlight the exact span.
- Case and plural handling for terms (`Kafka` vs `kafka`, `connector` vs `connectors`) with tests for each.
- Done when: a published benchmark file of 100+ labelled good and bad answers passes, and the README "Limits"
  section is shorter than it is today.
- Content hook: "The 500 users bug: why checking a number exists isn't enough."

## 0.3: Fits into real LLM code

Theme: be easy to drop into a stack.

- `aguarded()` async twin of `guarded()`, and a streaming check that flags a bad span before the answer finishes.
- Optional extras: `truth-guard[openai]`, `[anthropic]`, `[langchain]`, `[llamaindex]` with thin adapters
  (a guarded chat call, a retriever-to-FactSheet helper). No adapter in the core.
- `assert_supported(text, sources)` helper and a pytest plugin so evals can use it in one line.
- Typed result objects stay stable; add `GuardOutcome.attempts` history for debugging retries.
- Done when: each adapter has a runnable example in `examples/` that runs in CI against a fake client.
- Content hook: "Add a hallucination gate to your RAG app in 10 lines."

## 0.4: CI and team workflow

Theme: make it the thing teams put in their pipeline.

- Output formats: `--format text|json|markdown|junit|sarif` (SARIF shows violations on GitHub PRs).
- Official GitHub Action (`uses: surya-teja0518/truth-guard@v0`) and a `pre-commit` hook.
- Config in `pyproject.toml` (`[tool.truth-guard]`) so CLI flags are not repeated; `truth-guard init` scaffolds it.
- Baseline file for known, accepted violations, with a reason and an expiry date, so adoption does not need a clean slate.
- Done when: a sample repo uses the Action and a PR shows an inline annotation for a bad claim.
- Content hook: "Failing a pull request when the docs hallucinate."

## 0.5: Beyond tech vocabulary

Theme: work in domains other than software.

- Vocabulary packs as optional data: `finance`, `medical` (drug and dosage terms), `legal`, `product-names`.
  `vocabulary: [tech, finance]` combines them.
- User vocabulary files (`--vocab-file terms.txt`) and a documented plugin hook for third-party packs.
- Named-entity check (capitalised names, organisations, places) as an opt-in rule using simple deterministic patterns.
- Non-English support: Unicode word boundaries, decimal comma (`1,5` vs `1.5`), and at least one non-English
  test suite (start with Hindi and Spanish number formats).
- Done when: three domain packs ship with their own benchmark files and a contributor guide for adding more.
- Content hook: "Drug names and dosages: a guardrail for health chatbots."

## 0.6: Optional semantic layer

Theme: cover what regex cannot, without breaking the deterministic core.

- A pluggable `Verifier` protocol: after the deterministic checks pass, a user-supplied function (an LLM judge,
  an embedding check) can add violations. Off by default; the core never imports a model library.
- Claim splitting helper: break an answer into sentence-level claims and attach each to a source, so unchecked
  claims are reported ("coverage: 7 of 9 claims checked") instead of silently skipped.
- Report which parts of an answer were *not* checked, so a human knows where to look.
- Done when: the coverage number appears in CLI and JSON output and the docs explain the deterministic-first design.
- Content hook: "What a hallucination checker should admit it can't check."

## 1.0: Stable API

- Freeze the public API (`TruthGuard`, `FactSheet`, `Violation`, `guarded`, CLI exit codes, JSON schema) and
  document the deprecation policy.
- Make strict number matching the default; publish a migration note.
- Docs site with a getting-started guide, a rules reference and a gallery of real failures.
- Done when: 0.6 has been out for 4 weeks with no breaking issue open, and Python 3.10 to 3.14 are all green in CI.

## Keeping it alive between releases

- Label a few issues `good first issue` (new vocabulary entries, number formats, docs examples).
- Keep a public `ideas` list in GitHub Discussions; move accepted ideas into this file.
- Review this roadmap at each release and edit it. A roadmap that is never changed is a dead roadmap.
- After each release, post one short write-up using the content hook above and link the changelog.
