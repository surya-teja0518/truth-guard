# truth-guard

Deterministic hallucination checks for LLM output. Every **technical term**, **number** and **link** in the
text must come from facts you trust: a hand-written fact sheet, or the source documents the model was given
(RAG passages, release notes, a ticket). No LLM and no network, so the same input always gives the same
verdict, and it is cheap enough to run on every response and in CI.

```
$ truth-guard check-text examples/rag/answer.txt --source examples/rag/source.txt
term: 'MySQL' in answer: not in the facts
number: '50%' in answer: not in the facts
link: 'sales@orbit.example' in answer: link, email or phone number not in the facts

3 unsupported claim(s)
```

The source said PostgreSQL and 35%; the answer added MySQL, changed the number and invented a contact email.

## Install

```bash
pip install truth-guard
```

Python 3.10+. Depends only on pydantic and PyYAML.

## Use

### Check an answer against its sources (RAG, summaries, release notes)

```python
from truth_guard import GLOBAL, FactSheet, TruthGuard

sources = {
    "notes": "Orbit 3.2 adds PostgreSQL 16 support and cuts cold-start time by 35%.",
    "faq": "The Kafka connector batches up to 500 events per request.",
}
guard = TruthGuard(FactSheet.from_sources(sources))

for v in guard.check_text("Orbit 3.2 supports MySQL and starts 50% faster.", GLOBAL):
    print(v.feedback())
# term: 'MySQL' in text: not in the facts
# number: '50%' in text: not in the facts
```

`from_sources` makes one scope per source. Check against all of them with `GLOBAL` (`"*"`), or against one
source by name when a sentence must come from that source only.

### Check scoped claims against a fact sheet

Scopes let you catch a true fact moved to the wrong place: a skill used at one job claimed at another, a
feature of one product attributed to another.

```yaml
# facts.yaml
scopes:
  northwind:
    aliases: [Northwind Traders]
    terms: [Python, Airflow, Snowflake]
    facts:
      - Migrated 120 nightly jobs from cron to Airflow.
      - Cut warehouse cost by 30% with Snowflake clustering keys.
    links: [https://northwind.example/case-study]   # optional: links allowed besides any in the facts
term_aliases:
  PostgreSQL: [Postgres]
extra_terms: [Informatica]   # more words to watch for
vocabulary: [tech]           # built-in word lists: tech (default) or none
```

```yaml
# draft.yaml (what the LLM wrote, one claim per piece of text)
claims:
  - scope: northwind
    text: Migrated 120 nightly jobs to Airflow and streamed events with Kafka.
```

```
$ truth-guard check facts.yaml draft.yaml
term: 'Kafka' in claims[0] (northwind): not listed for scope 'northwind'
```

### Generate, check, retry

```python
from truth_guard import guarded

outcome = guarded(lambda feedback: my_llm_draft(feedback), guard, max_retries=2)
outcome.status   # "passed" | "rejected"
```

`guarded` calls your generator, checks the draft, and on failure calls it again with the violations as
one-line feedback, so the model can repair its own output: one attempt plus `max_retries`, then reject. If
the generator raises or returns malformed output, that becomes a violation (exception type only, never its
message, which can echo API keys) and nothing is re-raised.

### CLI

| Command | Checks |
|---|---|
| `truth-guard check FACTS.yaml DRAFT.yaml` | scoped claims against a fact sheet |
| `truth-guard check-text ANSWER --source DOC [--source ...]` | plain text against source documents (`-` = stdin) |

Options: `--json` for machine output; `check-text` also takes `--vocabulary tech|none`, `--term X`,
`--unknown-names` and `--strict-numbers`.
Exit codes: `0` supported, `1` violations, `2` bad input.

## What it checks

| Kind | Example | Rule |
|---|---|---|
| **term** | the source says PostgreSQL, the answer adds MySQL | every watched term must be in that scope's facts |
| **number** | the source says 35%, the answer says 50% | every number must appear in that scope's facts, after normalising (`2 TB+` = `2TB+`, `1,200` = `1.2k`, `$1.2M` = `$1.2 million`, `30 percent` = `thirty percent` = `30%`, ranges split) |
| **name** (opt-in) | the answer adds Collibra, which is on no word list | with `flag_unknown_names`, a capitalised or tool-like word must appear somewhere in that scope's facts |
| **date** | the source says 2026-12-14, the answer says Dec 19, 2026 | same date in any common format; a claim may be vaguer ("Dec 2026"), never more precise |
| **link** | the answer adds `sales@orbit.example` | URLs, emails and phone numbers must appear in the facts or the scope's `links` |
| **scope** | a claim tagged with a scope that doesn't exist | scope names and aliases must be in the fact sheet |

Watched terms are the built-in `tech` list (about 150 common tools: Python, Kafka, Snowflake, PostgreSQL,
LangGraph...), plus every term in your fact sheet and `extra_terms`. Use `vocabulary: [none]` in other
domains and list your own words (drug names, product names, part numbers).

## Design choices

- **Deterministic over LLM-as-judge.** A judge model can hallucinate too, costs a call per check and can
  give different answers on the same input.
- **Scoped, not global.** The most common confident error is a real fact in the wrong place. Checking
  against everything you know misses it.
- **Exact numbers.** "Close enough" is how 30% becomes 45%.
- **Links are suspicious by default.** A model fed untrusted input (a web page, a job post, an email) can be
  steered into planting a link or contact detail. Only links already in your facts pass.
- **Strict inputs.** Pydantic models with `extra="forbid"`, YAML loaded with `safe_load`: a typo in a fact
  sheet is an error, not a silently ignored key.

## Limits

A backstop for the most damaging errors, not a semantic verifier. Keep a human or a semantic check for the rest.

- **Only specifics are checked.** "The update is more reliable" has no term, number, date or link, so it passes.
- **Numbers are matched by value, not meaning.** "500 users" passes if the facts say "500 requests". `strict_numbers`
  (`--strict-numbers`) catches that for numbers without a unit.
- **Only listed terms are watched.** `flag_unknown_names` (`--unknown-names`) also flags names on no list. It is a
  heuristic: it can flag an ordinary capitalised word, and misses lowercase names or one that opens a sentence.
- **English-centric.** Word boundaries, number words, month names and number formats are English.

## Versioning

[Semantic versioning](https://semver.org). While the version is 0.x the API may still change between minor
versions; see [CHANGELOG.md](CHANGELOG.md).

## Where it comes from

The idea for truth-guard came while building CORTEX, my own LLM-powered job-search application, where every
tailored resume had to be checked for invented skills, numbers and links. This library is the reusable part.
CORTEX itself is private.

## AI assistance

Built by me with AI assistance. The idea, design decisions, review and maintenance are my own.

## Development

```bash
pip install -e ".[dev]"
pytest -q && ruff check src tests examples && ruff format --check src tests examples
```

Releases: bump `version` in `pyproject.toml`, add a CHANGELOG entry, merge, then publish a GitHub release
tagged `v<version>`. The release workflow tests, builds and uploads to PyPI with trusted publishing (no
stored token).

MIT licence.
