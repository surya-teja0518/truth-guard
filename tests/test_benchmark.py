"""Runs the labelled cases in benchmark.yaml. A false pass or false alarm becomes a new case there."""

from pathlib import Path

import pytest
import yaml

from truth_guard import GLOBAL, FactSheet, TruthGuard

CASES = yaml.safe_load((Path(__file__).parent / "benchmark.yaml").read_text(encoding="utf-8"))["cases"]


def test_benchmark_has_unique_names_and_a_healthy_size():
    names = [c["name"] for c in CASES]
    assert len(names) == len(set(names))
    assert len(CASES) >= 100


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_case(case):
    sources = case.get("sources") or {"source": case["source"]}
    guard = TruthGuard(
        FactSheet.from_sources(
            sources, strict_numbers=case.get("strict", False), flag_unknown_names=case.get("names", False)
        )
    )
    got = [[v.kind, v.claim] for v in guard.check_text(case["text"], GLOBAL)]
    assert got == [list(e) for e in case["expect"]]
