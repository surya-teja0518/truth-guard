# truth-guard

Deterministic hallucination checks for LLM-written text. You give it a **fact sheet** (what is true, grouped
into scopes such as an employer or a project) and an LLM **draft**. It flags every claim the facts don't
support. There's no LLM and no network, so the same input always gives the same verdict.

```
$ truth-guard check examples/facts.yaml examples/draft.yaml
term: 'Kafka' in claims[0] (northwind): not listed for scope 'northwind'
number: '45%' in claims[1] (Northwind Traders): not in the facts for scope 'Northwind Traders'
link: 'https://evil.example' in claims[2] (harbor-analytics): links, emails and phone numbers are not allowed in generated text

3 unsupported claim(s)
```

It was extracted from [CORTEX](#where-it-comes-from), my job-search agent. There it checks every resume the
LLM tailors before a human approves it.

## Why

LLMs asked to "tailor" a resume or a bio fail in predictable ways:

| Failure | Example | Check |
|---|---|---|
| Moves a skill to the wrong place | Kafka was used at job A; the draft says job B | **term**: every known tech term must be listed *for that scope* |
| Inflates a number | the fact says 30%; the draft says 45% | **number**: every number must appear in that scope's facts |
| Invents a tool | "built dashboards in Tableau" (never used) | **term**: a default vocabulary of ~60 common terms is watched, plus your own |
| Gets steered by untrusted input | a hostile job post makes the model plant a link or phone number | **link**: URLs, emails and phone numbers are always rejected |

## Use

```bash
pip install git+https://github.com/surya-teja0518/truth-guard
```

```python
from truth_guard import FactSheet, Scope, TruthGuard, guarded

facts = FactSheet(scopes={
    "acme": Scope(terms=["Python", "Kafka"], facts=["Reduced batch runtime by 40% across 12 pipelines."]),
})
guard = TruthGuard(facts)
guard.check_text("Cut runtime by 45% with Kafka and Spark.", "acme")
# -> number '45%', term 'Spark'

# Generate -> check -> retry with feedback, at most 2 retries, then reject:
outcome = guarded(lambda feedback: my_llm_draft(feedback), guard, max_retries=2)
outcome.status        # "passed" | "rejected"
```

`guarded` passes the previous attempt's violations back to your generator as one-line strings, so an LLM
can repair its own draft. If the generator raises or returns malformed output, that's recorded as a
violation (exception type only, never its message, which can echo API keys), and nothing is re-raised.

### Fact sheet

```yaml
scopes:
  northwind:
    aliases: [Northwind Traders]
    terms: [Python, Airflow, Snowflake]
    facts:
      - Migrated 120 nightly jobs from cron to Airflow.
term_aliases:
  PostgreSQL: [Postgres]
extra_terms: [Informatica]      # anything else to watch for
```

A claim's scope can be any scope name or alias, or `"*"` for text that isn't tied to one scope, such as a
summary. `"*"` allows any term or number in the whole sheet.

## Design choices

- **Deterministic over LLM-as-judge.** A judge model can hallucinate too, costs a call per check, and
  gives different answers on the same input. This guard is cheap enough to run on every draft and in CI.
- **Scoped, not global.** The common resume lie isn't an invented skill but a real skill moved to the
  wrong job. Checking against everything you've ever done misses that.
- **Numbers are normalised** (`2 TB+` = `2TB+`, `1,200` = `1200`, ranges split) and must match a fact
  exactly. "Close enough" is how 30% becomes 45%.
- **Strict input models** (Pydantic, `extra="forbid"`; YAML loaded with `safe_load`). A typo in a fact
  sheet is an error, not a silently ignored key.

## Limits (by design)

- A paraphrased claim with **no number and no known term** isn't checked ("led a team of engineers"). Keep
  a human review step; this guard is a backstop, not a replacement.
- It checks that a number **exists** in the scope's facts, not that it describes the **same thing**: "12
  pipelines" passes if 12 appears anywhere in that scope.
- Terms outside the default vocabulary and your fact sheet aren't detected. Add them to `extra_terms`.

## Where it comes from

In CORTEX, every tailored resume goes through generate → Truth Guard → retry (max 2) → human approval. On my
three real resumes it reports 0 violations. Planted errors (moved skills, inflated metrics, injected links)
are caught in its test suite. CORTEX itself is private; this library is the reusable part.

## Development

```bash
pip install -e ".[dev]"
pytest -q && ruff check .
```

MIT licence.
