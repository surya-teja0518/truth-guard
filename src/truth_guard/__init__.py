"""truth-guard: deterministic hallucination checks for LLM-written text against a fact sheet."""

from truth_guard.guard import (
    DEFAULT_TERMS,
    GLOBAL,
    Claim,
    Draft,
    FactSheet,
    GuardOutcome,
    Scope,
    TruthGuard,
    Violation,
    guarded,
    numbers_in,
)

__all__ = [
    "DEFAULT_TERMS",
    "GLOBAL",
    "Claim",
    "Draft",
    "FactSheet",
    "GuardOutcome",
    "Scope",
    "TruthGuard",
    "Violation",
    "guarded",
    "numbers_in",
]
__version__ = "0.1.0"
