"""truth-guard check FACTS.yaml DRAFT.yaml [--json]   exit 0 = supported, 1 = violations, 2 = bad input."""

from __future__ import annotations

import argparse
import json
import sys

import yaml
from pydantic import ValidationError

from truth_guard.guard import Draft, FactSheet, TruthGuard


def _load(path: str, model):
    with open(path, encoding="utf-8") as f:
        return model.model_validate(yaml.safe_load(f))  # safe_load: never constructs Python objects


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="truth-guard", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check a draft against a fact sheet")
    c.add_argument("facts")
    c.add_argument("draft")
    c.add_argument("--json", action="store_true", help="print violations as JSON")
    a = p.parse_args(argv)
    try:
        facts, draft = _load(a.facts, FactSheet), _load(a.draft, Draft)
    except (OSError, yaml.YAMLError, ValidationError) as e:
        print(f"truth-guard: bad input: {type(e).__name__}: {str(e).splitlines()[0][:200]}", file=sys.stderr)
        return 2
    v = TruthGuard(facts).check(draft)
    if a.json:
        print(json.dumps([x.model_dump() for x in v], indent=2))
    elif v:
        for x in v:
            print(x.feedback())
        print(f"\n{len(v)} unsupported claim(s)")
    else:
        print(f"ok: {len(draft.claims)} claim(s), all supported")
    return 1 if v else 0


if __name__ == "__main__":
    raise SystemExit(main())
