"""Deterministic hallucination guard for LLM-written text.

You give it a fact sheet (what is true, grouped into scopes such as a source document, a product, a
customer or an employer) and an LLM draft (pieces of text, each tagged with the scope it talks about). It
reports every claim in the draft that the fact sheet does not support. A fact sheet can be written by hand
or built from source text with `FactSheet.from_sources` (e.g. the passages a RAG system retrieved):

  term    a known technical term (Kafka, Snowflake, LangGraph...) that is not listed for that scope
  number  a number or metric (40%, 2TB+, 15-20 hours, $1.2M) that does not appear in that scope's facts
  link    a URL, email address or phone number that is not in the facts (an LLM fed untrusted input can be
          steered into planting one)
  scope   the draft names a scope the fact sheet does not have

No LLM, no network: the same input always gives the same verdict, so it can sit in CI or in front of an
approval step. It is a backstop, not a semantic verifier: a paraphrased claim with no number and no known
term is not checked (see README, "Limits").
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

GLOBAL = "*"  # scope name meaning "anything in the fact sheet" (summaries, cover notes)

# Common technical terms. Any of these, or any term listed in the fact sheet, found in draft text must be
# listed for the claim's scope. "Go" and "R" are left out on purpose: too ambiguous in prose.
DEFAULT_TERMS = [
    "Python",
    "Java",
    "Scala",
    "SQL",
    "PL/SQL",
    "Golang",
    "Rust",
    "C++",
    "C#",
    "JavaScript",
    "TypeScript",
    "Spark",
    "PySpark",
    "Hadoop",
    "Hive",
    "Kafka",
    "Flink",
    "Airflow",
    "dbt",
    "Snowflake",
    "Databricks",
    "Azure Data Factory",
    "BigQuery",
    "Redshift",
    "Glue",
    "EMR",
    "AWS",
    "Azure",
    "GCP",
    "S3",
    "Lambda",
    "Kubernetes",
    "Docker",
    "OpenShift",
    "Terraform",
    "Jenkins",
    "Oracle",
    "PostgreSQL",
    "MySQL",
    "MongoDB",
    "Cassandra",
    "Redis",
    "Elasticsearch",
    "SQL Server",
    "Power BI",
    "Tableau",
    "Looker",
    "Flask",
    "Django",
    "FastAPI",
    "React",
    "Streamlit",
    "TensorFlow",
    "PyTorch",
    "scikit-learn",
    "LangChain",
    "LangGraph",
    "LLM",
    "RAG",
    "MLflow",
    "Delta Lake",
    "Iceberg",
]

# Named word lists to watch for, chosen per fact sheet (FactSheet.vocabulary). "none" = only your own terms.
VOCABULARIES: dict[str, list[str]] = {"tech": DEFAULT_TERMS, "none": []}

_NUM = re.compile(
    r"(?<![A-Za-z]-)(?<![\w.])[$₹€£]?\d+(?:[.,]\d+)*"
    r"(?:\s?(?:%|x|k|m|b|mn|bn|cr|million|billion|thousand|lakhs?|crores?|tb|gb|pb|hrs?|hours?|ms))?\+?(?![\w%+])",
    re.IGNORECASE,
)
_LINKISH = re.compile(
    r"(?:https?://|www\.)[^\s<>\"')]*|[\w.+-]+@[\w-]+\.[\w.]+|(?<!\d)\+?\d[\d\s-]{8,}\d(?!\d)", re.IGNORECASE
)

Kind = Literal["term", "number", "link", "scope", "schema", "generator_error"]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _link_key(s: str) -> str:
    """Links compare without case, trailing punctuation, a trailing slash or spaces/dashes in phone numbers."""
    s = s.strip().rstrip(".,;:!?").rstrip("/").lower()
    return re.sub(r"[\s-]", "", s) if re.fullmatch(r"\+?[\d\s-]+", s) else s


def links_in(text: str) -> set[str]:
    return {_link_key(m.group(0)) for m in _LINKISH.finditer(text)}


def numbers_in(text: str) -> set[str]:
    """Number tokens, normalised: '2 TB+' -> '2tb+', '1,200' -> '1200', '15–20 hours' -> {'15', '20hours'}."""
    return {re.sub(r"[\s,]", "", m.group(0)).lower() for m in _NUM.finditer(text)}


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    terms: list[str] = Field(default_factory=list, description="technical terms true for this scope")
    facts: list[str] = Field(default_factory=list, description="source sentences; their numbers are allowed")
    aliases: list[str] = Field(default_factory=list, description="other names for this scope")
    links: list[str] = Field(
        default_factory=list, description="URLs / emails / phone numbers allowed for this scope (besides any in facts)"
    )


class FactSheet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scopes: dict[str, Scope]
    term_aliases: dict[str, list[str]] = Field(
        default_factory=dict, description="canonical term -> spellings (PostgreSQL: [Postgres])"
    )
    extra_terms: list[str] = Field(default_factory=list, description="vocabulary to watch for besides the defaults")
    vocabulary: list[str] = Field(
        default_factory=lambda: ["tech"], description=f"built-in word lists to watch for: {sorted(VOCABULARIES)}"
    )

    def model_post_init(self, context, /) -> None:
        unknown = [v for v in self.vocabulary if v not in VOCABULARIES]
        if unknown:
            raise ValueError(f"unknown vocabulary {unknown}; choose from {sorted(VOCABULARIES)}")

    @classmethod
    def from_sources(
        cls,
        sources: dict[str, str],
        vocabulary: Iterable[str] = ("tech",),
        extra_terms: Iterable[str] = (),
        term_aliases: dict[str, list[str]] | None = None,
    ) -> FactSheet:
        """One scope per source text (e.g. retrieved passages, a product spec, a ticket). Its facts are the text
        itself and its terms are the watched terms that occur in it, so a draft may only use terms and numbers
        that its source contains. Check text against all of them at once with scope '*'."""
        vocabulary, extra_terms, term_aliases = list(vocabulary), list(extra_terms), dict(term_aliases or {})
        sheet = cls(scopes={}, vocabulary=vocabulary, extra_terms=extra_terms, term_aliases=term_aliases)
        finder = TruthGuard(sheet)
        scopes = {name: Scope(terms=sorted(set(finder.terms_in(text))), facts=[text]) for name, text in sources.items()}
        return cls(scopes=scopes, vocabulary=vocabulary, extra_terms=extra_terms, term_aliases=term_aliases)


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: str = Field(description=f"a scope name or alias from the fact sheet, or '{GLOBAL}' for anything")
    text: str


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: list[Claim]


class Violation(BaseModel):
    kind: Kind
    claim: str
    where: str
    reason: str

    def feedback(self) -> str:
        """One line to send back to the generator so it can fix the draft."""
        return f"{self.kind}: '{self.claim}' in {self.where}: {self.reason}"


class GuardOutcome(BaseModel):
    status: Literal["passed", "rejected"]
    draft: Draft | None
    attempts: int
    violations: list[Violation]  # from the last attempt; empty when passed


def _term_regex(terms: Iterable[str]) -> re.Pattern | None:
    terms = {t for t in terms if t.strip()}
    if not terms:
        return None
    alts = sorted((re.escape(t) for t in terms), key=len, reverse=True)  # longest first: "Spark" vs "PySpark"
    return re.compile(r"(?<![\w+#.])(?:" + "|".join(alts) + r")(?:'?s)?(?![\w+#])", re.IGNORECASE)


class TruthGuard:
    def __init__(self, facts: FactSheet, default_terms: Iterable[str] | None = None):
        """default_terms overrides the fact sheet's `vocabulary` (kept for 0.1 callers)."""
        self.facts = facts
        if default_terms is None:
            default_terms = [t for v in facts.vocabulary for t in VOCABULARIES[v]]
        self._canon: dict[str, str] = {}
        for canon, spellings in facts.term_aliases.items():
            for s in (canon, *spellings):
                self._canon[norm(s)] = norm(canon)
        scope_terms = [t for sc in facts.scopes.values() for t in sc.terms]
        vocab = {
            *default_terms,
            *facts.extra_terms,
            *scope_terms,
            *(s for c, sp in facts.term_aliases.items() for s in (c, *sp)),
        }
        self._vocab = {norm(t) for t in vocab}
        self._rx = _term_regex(vocab)
        self._scope_of: dict[str, str] = {}
        for name, sc in facts.scopes.items():
            for n in (name, *sc.aliases):
                self._scope_of[norm(n)] = name
        self._global = (
            set().union(*(self._terms(sc) for sc in facts.scopes.values())) if facts.scopes else set(),
            numbers_in(_LINKISH.sub(" ", " ".join(f for sc in facts.scopes.values() for f in sc.facts))),
            set().union(*(self._links(sc) for sc in facts.scopes.values())) if facts.scopes else set(),
        )

    @staticmethod
    def _links(sc: Scope) -> set[str]:
        return links_in(" ".join(sc.facts)) | {_link_key(x) for x in sc.links}

    def _c(self, term: str) -> str:
        return self._canon.get(norm(term), norm(term))

    def _terms(self, sc: Scope) -> set[str]:
        return {self._c(t) for t in sc.terms}

    def terms_in(self, text: str) -> list[str]:
        if not self._rx:
            return []
        out = []
        for m in self._rx.finditer(text):
            t = m.group(0)
            if norm(t) not in self._vocab:  # "LLMs" -> "LLM", unless the plural itself is a term ("Kubernetes")
                t = re.sub(r"'?s$", "", t, flags=re.IGNORECASE)
            out.append(t)
        return out

    def check_text(self, text: str, scope: str, where: str = "text") -> list[Violation]:
        if scope == GLOBAL:
            terms, nums, links = self._global
        else:
            name = self._scope_of.get(norm(scope))
            if name is None:
                return [Violation(kind="scope", claim=scope, where=where, reason="not a scope in the fact sheet")]
            sc = self.facts.scopes[name]
            terms, nums = self._terms(sc), numbers_in(_LINKISH.sub(" ", " ".join(sc.facts)))
            links = self._links(sc)
        v = []
        listed = "not in the facts" if scope == GLOBAL else f"not listed for scope '{scope}'"
        in_facts = "not in the facts" if scope == GLOBAL else f"not in the facts for scope '{scope}'"
        bare = _LINKISH.sub(" ", text)  # a link is judged once, as a link: its digits are not loose numbers
        for t in self.terms_in(bare):
            if self._c(t) not in terms:
                v.append(Violation(kind="term", claim=t, where=where, reason=listed))
        for n in sorted(numbers_in(bare) - nums):
            v.append(Violation(kind="number", claim=n, where=where, reason=in_facts))
        for m in _LINKISH.finditer(text):
            if _link_key(m.group(0)) in links:
                continue
            v.append(
                Violation(
                    kind="link",
                    claim=m.group(0).rstrip(".,;:!?")[:40],
                    where=where,
                    reason=f"link, email or phone number {in_facts}",
                )
            )
        return v

    def check(self, draft: Draft) -> list[Violation]:
        out: list[Violation] = []
        for i, c in enumerate(draft.claims):
            out += self.check_text(c.text, c.scope, where=f"claims[{i}] ({c.scope})")
        return out


Generator = Callable[[list[str]], "Draft | dict"]


def guarded(generate: Generator, guard: TruthGuard, max_retries: int = 2) -> GuardOutcome:
    """Call generate(feedback) until the guard passes: 1 attempt + max_retries, then reject.

    feedback is [] on the first call, then the previous attempt's violations as one-line strings, so an LLM
    generator can repair its own draft. Anything the generator raises is recorded as a violation (type name
    only: provider errors can echo request details), never re-raised."""
    feedback: list[str] = []
    violations: list[Violation] = []
    for attempt in range(1, max_retries + 2):
        draft = None
        try:
            raw = generate(feedback)
            draft = raw if isinstance(raw, Draft) else Draft.model_validate(raw)
        except ValidationError as e:
            violations = [
                Violation(kind="schema", claim=str(err["loc"]), where="generator output", reason=err["msg"])
                for err in e.errors()[:10]
            ]
        except Exception as e:  # noqa: BLE001 - generator (LLM) down or returned garbage
            violations = [
                Violation(kind="generator_error", claim=type(e).__name__, where="generator", reason="generator raised")
            ]
        else:
            violations = guard.check(draft)
        if draft is not None and not violations:
            return GuardOutcome(status="passed", draft=draft, attempts=attempt, violations=[])
        feedback = [v.feedback() for v in violations]
    return GuardOutcome(status="rejected", draft=None, attempts=max_retries + 1, violations=violations)
