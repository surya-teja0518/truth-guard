"""truth-guard: deterministic hallucination checks for LLM-written text against a fact sheet."""

from truth_guard.guard import (
    DEFAULT_TERMS,
    GLOBAL,
    VOCABULARIES,
    Claim,
    Draft,
    FactSheet,
    GuardOutcome,
    Scope,
    TruthGuard,
    Violation,
    guarded,
    links_in,
    numbers_in,
)

__all__ = [
    "DEFAULT_TERMS",
    "GLOBAL",
    "VOCABULARIES",
    "Claim",
    "Draft",
    "FactSheet",
    "GuardOutcome",
    "Scope",
    "TruthGuard",
    "Violation",
    "guarded",
    "links_in",
    "numbers_in",
]
__version__ = "0.2.0"
