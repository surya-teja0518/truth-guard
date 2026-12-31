"""truth-guard: check LLM-written text against facts. Exit 0 = supported, 1 = violations, 2 = bad input.

truth-guard check FACTS.yaml DRAFT.yaml [--json]              scoped claims against a fact sheet
truth-guard check-text ANSWER.txt --source DOC.txt [--source ...] [--vocabulary tech] [--term X] [--strict-numbers]
                       [--unknown-names] [--json]
                                                              plain text against source documents
                                                              (ANSWER '-' = stdin)
"""

from __future__ import annotations

import argparse
import json
import sys

import yaml
from pydantic import ValidationError

from truth_guard.guard import GLOBAL, VOCABULARIES, Draft, FactSheet, TruthGuard, Violation


def _load(path: str, model):
    with open(path, encoding="utf-8") as f:
        return model.model_validate(yaml.safe_load(f))  # safe_load: never constructs Python objects


def _read(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def _report(v: list[Violation], n: int, as_json: bool) -> int:
    if as_json:
        print(json.dumps([x.model_dump() for x in v], indent=2))
    elif v:
        for x in v:
            print(x.feedback())
        print(f"\n{len(v)} unsupported claim(s)")
    else:
        print(f"ok: {n} claim(s), all supported")
    return 1 if v else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="truth-guard", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check a draft against a fact sheet")
    c.add_argument("facts")
    c.add_argument("draft")
    c.add_argument("--json", action="store_true", help="print violations as JSON")
    t = sub.add_parser("check-text", help="check plain text against one or more source documents")
    t.add_argument("answer", help="the text to check, or - for stdin")
    t.add_argument("--source", action="append", required=True, help="a source document (repeatable)")
    t.add_argument("--vocabulary", action="append", choices=sorted(VOCABULARIES), help="built-in word list(s)")
    t.add_argument("--term", action="append", default=[], help="an extra term to watch for (repeatable)")
    t.add_argument("--unknown-names", action="store_true", help="also flag names found nowhere in the sources")
    t.add_argument("--strict-numbers", action="store_true", help="a bare number must sit next to the same noun")
    t.add_argument("--json", action="store_true", help="print violations as JSON")
    a = p.parse_args(argv)
    if a.cmd == "check-text":
        try:
            answer = _read(a.answer)
            sources = {path: _read(path) for path in a.source}
        except (OSError, UnicodeDecodeError) as e:
            print(f"truth-guard: bad input: {type(e).__name__}", file=sys.stderr)
            return 2
        sheet = FactSheet.from_sources(
            sources,
            vocabulary=a.vocabulary or ["tech"],
            extra_terms=a.term,
            strict_numbers=a.strict_numbers,
            flag_unknown_names=a.unknown_names,
        )
        return _report(TruthGuard(sheet).check_text(answer, GLOBAL, where="answer"), 1, a.json)
    try:
        facts, draft = _load(a.facts, FactSheet), _load(a.draft, Draft)
    except (OSError, yaml.YAMLError, ValidationError) as e:
        print(f"truth-guard: bad input: {type(e).__name__}: {str(e).splitlines()[0][:200]}", file=sys.stderr)
        return 2
    return _report(TruthGuard(facts).check(draft), len(draft.claims), a.json)


if __name__ == "__main__":
    raise SystemExit(main())
