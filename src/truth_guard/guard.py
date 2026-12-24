"""Deterministic hallucination guard for LLM-written text.

You give it a fact sheet (what is true, grouped into scopes such as a source document, a product, a
customer or an employer) and an LLM draft (pieces of text, each tagged with the scope it talks about). It
reports every claim in the draft that the fact sheet does not support. A fact sheet can be written by hand
or built from source text with `FactSheet.from_sources` (e.g. the passages a RAG system retrieved):

  term    a known technical term (Kafka, Snowflake, LangGraph...) that is not listed for that scope
  name    (opt-in, flag_unknown_names) a capitalised or tool-like word that appears nowhere in that scope's facts
  number  a number or metric (40%, 2TB+, 15-20 hours, $1.2M) that does not appear in that scope's facts
  date    a calendar date ("Dec 14, 2026", "2026-12-14", "Dec 2026") that disagrees with that scope's facts
  link    a URL, email address or phone number that is not in the facts (an LLM fed untrusted input can be
          steered into planting one)
  scope   the draft names a scope the fact sheet does not have

No LLM, no network: the same input always gives the same verdict, so it can sit in CI or in front of an
approval step. It is a backstop, not a semantic verifier: a paraphrased claim with no number and no known
term is not checked (see README, "Limits").
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from decimal import Decimal, InvalidOperation
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

GLOBAL = "*"  # scope name meaning "anything in the fact sheet" (summaries, cover notes)

# Common technical terms. Any of these, or any term listed in the fact sheet, found in draft text must be
# listed for the claim's scope. Names that are also everyday
# words ("Go", "R", "Excel", "Slack", "Swift") are left out on purpose; flag_unknown_names catches most of them.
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
    "Ruby",
    "PHP",
    "Perl",
    "Kotlin",
    "MATLAB",
    "SAS",
    "SPSS",
    "VBA",
    "Bash",
    "Linux",
    "Git",
    "GitHub",
    "GitLab",
    "Bitbucket",
    "Jira",
    "Ansible",
    "CircleCI",
    "Prometheus",
    "Grafana",
    "Datadog",
    "Splunk",
    "Kibana",
    "Logstash",
    "RabbitMQ",
    "DynamoDB",
    "MariaDB",
    "SQLite",
    "Neo4j",
    "HBase",
    "Teradata",
    "Vertica",
    "Netezza",
    "Greenplum",
    "DB2",
    "Informatica",
    "Talend",
    "DataStage",
    "SSIS",
    "SSRS",
    "SSAS",
    "Fivetran",
    "Airbyte",
    "Matillion",
    "Alteryx",
    "Dagster",
    "NiFi",
    "Sqoop",
    "Oozie",
    "Trino",
    "Athena",
    "Kinesis",
    "SageMaker",
    "CloudFormation",
    "EC2",
    "EKS",
    "Dataproc",
    "Vertex AI",
    "Microsoft Fabric",
    "Qlik",
    "QlikView",
    "MicroStrategy",
    "Power Query",
    "SAP",
    "Salesforce",
    "ServiceNow",
    "HubSpot",
    "QuickBooks",
    "Shopify",
    "WordPress",
    "Figma",
    "AutoCAD",
    "SolidWorks",
    "Node.js",
    "Next.js",
    "Vue.js",
    "Angular",
    "Spring Boot",
    "GraphQL",
    "gRPC",
    "Selenium",
    "Pandas",
    "NumPy",
    "Matplotlib",
    "Keras",
    "XGBoost",
    "LightGBM",
    "Hugging Face",
    "OpenCV",
    "spaCy",
    "NLTK",
    "LlamaIndex",
    "OpenAI",
    "ChatGPT",
    "Pinecone",
    "FAISS",
]

# Named word lists to watch for, chosen per fact sheet (FactSheet.vocabulary). "none" = only your own terms.
VOCABULARIES: dict[str, list[str]] = {"tech": DEFAULT_TERMS, "none": []}

_NUM = re.compile(
    r"(?<![A-Za-z]-)(?<![\w.])[$₹€£]?\d+(?:[.,]\d+)*"
    r"(?:\s?(?:%|x|k|m|b|mn|bn|cr|million|billion|thousand|lakhs?|crores?|percent|per\scent|tb|gb|pb|hrs?|hours?|ms))?\+?(?![\w%+])",
    re.IGNORECASE,
)
_LINKISH = re.compile(
    r"(?:https?://|www\.)[^\s<>\"')]*|(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.]+"
    # phone numbers, but not "2019 - 2023", "2026-12-14" or "14-12-2026"
    r"|(?<!\d)(?<!\d-)(?!(?:19|20)\d\d\s*-\s*(?:(?:19|20)\d\d|\d\d?-\d\d?)(?!\d)|\d\d?-\d\d?-(?:19|20)\d\d(?!\d))"
    r"\+?\d[\d\s-]{8,}\d(?!\d)",
    re.IGNORECASE,
)

Kind = Literal["term", "name", "number", "date", "link", "scope", "schema", "generator_error"]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _link_key(s: str) -> str:
    """Links compare without case, trailing punctuation, a trailing slash or spaces/dashes in phone numbers."""
    s = s.strip().rstrip(".,;:!?").rstrip("/").lower()
    return re.sub(r"[\s-]", "", s) if re.fullmatch(r"\+?[\d\s-]+", s) else s


def links_in(text: str) -> set[str]:
    return {_link_key(m.group(0)) for m in _LINKISH.finditer(text)}


# Scale words multiply the number ("1.2M" -> 1200000); other units stay attached ("30%", "2tb", "15 hours").
_SCALE = {
    "k": 10**3,
    "thousand": 10**3,
    "m": 10**6,
    "mn": 10**6,
    "million": 10**6,
    "b": 10**9,
    "bn": 10**9,
    "billion": 10**9,
    "lakh": 10**5,
    "lakhs": 10**5,
    "cr": 10**7,
    "crore": 10**7,
    "crores": 10**7,
}
_UNITS = {"percent": "%", "hr": "hours", "hrs": "hours", "hour": "hours"}
_NUM_PARTS = re.compile(r"([$₹€£]?)(\d+(?:[.,]\d+)*)\s?([a-z%]*)(\+?)")
_WORD = re.compile(r"[A-Za-z][A-Za-z'-]*")
_STOP = frozenset(
    {
        "a",
        "an",
        "the",
        "of",
        "in",
        "on",
        "at",
        "to",
        "for",
        "from",
        "by",
        "with",
        "and",
        "or",
        "as",
        "is",
        "are",
        "was",
        "were",
        "per",
        "across",
        "over",
        "under",
        "into",
        "than",
        "that",
        "this",
        "these",
        "those",
        "it",
        "its",
        "their",
        "our",
        "your",
        "about",
        "each",
        "every",
        "all",
    }
)


class NumMatch(NamedTuple):
    token: str  # normalised text, as shown in violations: "2 TB+" -> "2tb+"
    key: tuple  # what is compared: ("$", "1200000", "", False) for "$1.2M"
    start: int
    end: int
    after: tuple[str, ...]  # words that follow a bare number ("500 active users" -> active, user)


# ---- numbers written as words: "forty percent", "two million", "three hundred" ----
_SMALL = {
    w: i
    for i, w in enumerate(
        [
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
        ],
        start=1,
    )
}
_TENS = {
    w: i * 10
    for i, w in enumerate(["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"], start=2)
}
_WORD_SCALE = {"thousand": 10**3, "lakh": 10**5, "million": 10**6, "crore": 10**7, "billion": 10**9}
_SUB = rf"(?:(?:{'|'.join(_TENS)})(?:[\s-](?:{'|'.join(list(_SMALL)[:9])}))?|(?:{'|'.join(sorted(_SMALL, key=len, reverse=True))}))"
_HUND = rf"{_SUB}(?:\s+hundred(?:\s+(?:and\s+)?{_SUB})?)?"
_SCALES = rf"(?:{'|'.join(_WORD_SCALE)})s?"
_NUM_WORDS = re.compile(
    rf"(?<![\w-])(?<!point\s)(?P<n>{_HUND}(?:\s+{_SCALES}(?:\s+(?:and\s+)?{_HUND})?)*)"
    r"(?:[\s-]*(?P<unit>percent|per\scent|%|hours?|hrs?|tb|gb|pb|ms))?(?!\w)",
    re.IGNORECASE,
)

_TIME_NOUN = re.compile(r"[\s-]+(?:years?|months?|weeks?|days?|minutes?)\b", re.IGNORECASE)  # "seven years"

# ---- calendar dates ----
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MON = (
    r"(?=[A-Z])(?i:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?"
    r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?![A-Za-z])\.?"  # capitalised only: "may 5" is not a date
)
_YEAR = r"(?:(?:19|20)\d\d|['’]\d\d)(?!\d)"  # 2023 or '23
_DAY = r"\d{1,2}(?:st|nd|rd|th)?(?![\w%]|[.,]\d)"
_DATE = re.compile(
    rf"(?<![\w.,/-])(?:"
    rf"(?P<m1>{_MON})\s*(?:[-–—]|to)\s*(?P<m2>{_MON}),?\s+(?P<y1>{_YEAR})"  # Jan - Mar 2024
    rf"|(?P<m9>{_MON})\s+(?P<d9>\d\d?)\s*[-–—]\s*(?P<e9>\d\d?),?\s+(?P<y9>{_YEAR})"  # Dec 14-16, 2026
    rf"|(?P<m3>{_MON}),?\s+(?P<y3>{_YEAR})"  # Dec 2026
    rf"|(?P<m4>{_MON})\s+(?P<d4>{_DAY})(?:,?\s+(?P<y4>{_YEAR}))?"  # Dec 14, 2026
    rf"|(?P<d5>{_DAY})\s+(?:of\s+)?(?P<m5>{_MON})(?:,?\s+(?P<y5>{_YEAR}))?"  # 14 Dec 2026
    rf"|(?P<y6>(?:19|20)\d\d)[-/](?P<m6>\d\d)[-/](?P<d6>\d\d)(?!\d)"  # 2026-12-14
    rf"|(?P<a7>\d\d?)(?P<sep>[-/.])(?P<b7>\d\d?)(?P=sep)(?P<y7>{_YEAR})"  # 14/12/2026 or 12/14/2026
    rf"|(?P<m8>\d\d?)/(?P<y8>{_YEAR})"  # 12/2026
    rf")"
)


class DateMatch(NamedTuple):
    readings: tuple[tuple[int | None, int, int | None], ...]  # (year, month, day); "01/02/2023" has two
    span: tuple[int, int]
    all_needed: bool  # "Jan - Mar 2024" is two dates, both needed; "01/02/2023" is one date read two ways


def _date_matches(text: str) -> list[DateMatch]:
    out = []
    for m in _DATE.finditer(text):
        g = {k: v for k, v in m.groupdict().items() if v is not None}

        def month(k, g=g) -> int:
            return int(g[k]) if g[k].isdigit() else _MONTHS.index(g[k][:3].lower()) + 1

        def day(k, g=g) -> int | None:
            return int(re.sub(r"\D", "", g[k])) if k in g else None

        def year(k, g=g) -> int | None:
            return (int(g[k]) if g[k].isdigit() else 2000 + int(g[k][1:])) if k in g else None

        both = "m1" in g or "m9" in g
        if "m9" in g:
            readings = [(year("y9"), month("m9"), day("d9")), (year("y9"), month("m9"), day("e9"))]
        elif both:
            readings = [(year("y1"), month("m1"), None), (year("y1"), month("m2"), None)]
        elif "a7" in g:
            a, b, y = int(g["a7"]), int(g["b7"]), year("y7")
            readings = [(y, b, a), (y, a, b)]
        else:
            n = next(i for i in "34568" if f"m{i}" in g)
            readings = [(year(f"y{n}"), month(f"m{n}"), day(f"d{n}"))]
        ok = [(y, mo, d) for y, mo, d in readings if 1 <= mo <= 12 and (d is None or 1 <= d <= 31)]
        if ok:
            out.append(DateMatch(tuple(dict.fromkeys(ok)), m.span(), both))
    return out


def _blank_dates(text: str, dates: list[DateMatch]) -> str:
    for d in dates:
        a, b = d.span
        text = text[:a] + " " * (b - a) + text[b:]
    return text


def _date_supported(d: DateMatch, facts: set[tuple[int | None, int, int | None]]) -> bool:
    """A claim may be vaguer than the facts ("Dec 2026" for "Dec 14, 2026") but never more precise."""

    def ok(c) -> bool:
        return any(c[1] == f[1] and c[0] in (None, f[0]) and c[2] in (None, f[2]) for f in facts)

    return (all if d.all_needed else any)(ok(r) for r in d.readings)


def _blank_links(text: str) -> str:
    """Links are judged as links, not as loose numbers. Blank them out, keeping every character offset."""
    return _LINKISH.sub(lambda m: " " * len(m.group(0)), text)


def _number_key(raw: str, token: str) -> tuple:
    """(currency, value, unit, plus). '30 percent' and '30%' agree; '$1.2M', '1.2m' and '1,200,000' agree."""
    m = _NUM_PARTS.fullmatch(re.sub(r"per\scent", "percent", raw.strip().lower()))
    if not m:
        return ("?", token, "", False)
    cur, digits, unit, plus = m.groups()
    digits = digits.replace(",", "")
    try:
        if unit in _SCALE:
            value, unit = format((Decimal(digits) * _SCALE[unit]).normalize(), "f"), ""
        else:
            Decimal(digits)
            value = digits
    except InvalidOperation:  # "3.2.1" and other version-like strings are compared as written
        return ("?", token, "", False)
    return (cur, value, _UNITS.get(unit, unit), bool(plus))


def _after_words(text: str, end: int) -> tuple[str, ...]:
    seg = re.split(r"[.;:!?\n\d]", text[end : end + 60], maxsplit=1)[0]
    words = []
    for w in _WORD.findall(seg)[:3]:
        w = w.lower().removesuffix("'s")
        if w in _STOP:
            continue
        words.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return tuple(words[:2])


def _number_matches(text: str) -> list[NumMatch]:
    out = []
    for m in _NUM.finditer(text):
        raw = m.group(0)
        token = re.sub(r"[\s,]", "", raw).lower()
        key = _number_key(raw, token)
        bare_number = key[0] != "?" and key[2] == ""
        out.append(NumMatch(token, key, m.start(), m.end(), _after_words(text, m.end()) if bare_number else ()))
    return out


def _word_value(words: str) -> int:
    total = part = 0
    for w in re.split(r"[\s-]+", words.lower()):
        scale = _WORD_SCALE.get(w) or _WORD_SCALE.get(w.removesuffix("s"))
        if scale:
            total, part = total + part * scale, 0
        elif w == "hundred":
            part *= 100
        else:
            part += _SMALL.get(w, 0) + _TENS.get(w, 0)  # "and" adds nothing
    return total + part


def _number_word_matches(text: str, bare: bool) -> list[NumMatch]:
    """Spelled-out numbers. In a claim only those with a unit, a scale or a span of time count ("forty percent", "two million", "seven years"), so
    "one of the" is left alone; in the facts (bare=True) every one counts, so "three pipelines" backs "3 pipelines"."""
    out = []
    for m in _NUM_WORDS.finditer(text):
        words, unit = m.group("n"), (m.group("unit") or "").lower()
        value = _word_value(words)
        counted = unit or re.search(rf"hundred|{_SCALES}", words, re.IGNORECASE)
        if not bare and not counted and not (value > 1 and _TIME_NOUN.match(text, m.end())):
            continue
        unit = "%" if unit.startswith("per") else _UNITS.get(unit, unit)
        key = ("", str(value), unit, False)
        token = re.sub(r"\s+", " ", m.group(0)).lower()
        out.append(NumMatch(token, key, m.start(), m.end(), () if unit else _after_words(text, m.end())))
    return out


def numbers_in(text: str) -> set[str]:
    """Number tokens, normalised: '2 TB+' -> '2tb+', '1,200' -> '1200', '15–20 hours' -> {'15', '20hours'}."""
    return {nm.token for nm in _number_matches(text)}


class NumberFacts(NamedTuple):
    keys: set[tuple]
    after: dict[tuple, set[str]]  # the words that follow each number (for strict_numbers)
    dates: set[tuple[int | None, int, int | None]]


def _number_facts(texts: Iterable[str]) -> NumberFacts:
    """Every number and date found in the facts."""
    facts = NumberFacts(set(), defaultdict(set), set())
    for t in texts:
        t = _blank_links(t)
        dates = _date_matches(t)
        for d in dates:
            facts.dates.update(d.readings)
            facts.keys.update(("", str(y), "", False) for y, _, _ in d.readings if y)  # "in 2026" is backed too
        t = _blank_dates(t, dates)
        for nm in _number_matches(t) + _number_word_matches(t, bare=True):
            for k in (nm.key, ("", *nm.key[1:])):  # a fact without a currency sign also backs a claim without one
                facts.keys.add(k)
                facts.after[k].update(nm.after)
    return facts


# Capitalised words that are not names: calendar words and common document headings.
_NOT_NAMES = (
    frozenset(
        [
            "i",
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
            "jan",
            "feb",
            "mar",
            "apr",
            "jun",
            "jul",
            "aug",
            "sep",
            "sept",
            "oct",
            "nov",
            "dec",
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
            "sunday",
            "present",
            "current",
            "experience",
            "education",
            "skills",
            "summary",
            "profile",
            "projects",
            "certifications",
            "achievements",
            "responsibilities",
            "references",
            "contact",
            "languages",
            "interests",
            "awards",
            "technologies",
            "tools",
            "objective",
            "work",
            "professional",
            "technical",
            "key",
            "email",
            "phone",
            "however",
        ]
    )
    | _STOP
)
_NAME_WORD = re.compile(r"[A-Za-z][\w+#]*(?:[./&'’-][A-Za-z0-9][\w+#]*)*")


_LINE_ENDS = re.compile(r"[^\w\n]*(?:\n|$)")
_LIST_GOES_ON = re.compile(r",\s*[A-Z]")


def _parts(word: str) -> list[str]:
    return [p for p in re.split(r"[./&'’-]", word) if p]


def _words_in(text: str) -> set[str]:
    """Every word of the facts, lowercased, whole and split: 'CI/CD' -> {'ci/cd', 'ci', 'cd'}."""
    out: set[str] = set()
    for m in _NAME_WORD.finditer(text):
        out.add(m.group(0).lower())
        out.update(p.lower() for p in _parts(m.group(0)))
    return out


def _is_tool_like(word: str) -> bool:
    """SAP, FastAPI, dbtCloud, Db2: a capital or digit after the first letter. A name wherever it stands."""
    return any(c.isupper() for c in word[1:]) or (word[0].isupper() and any(c.isdigit() for c in word))


def _names_in(text: str) -> list[tuple[str, int, int]]:
    """Words that look like names. A plain capitalised word that opens a sentence is skipped (it may be any word),
    unless it stands alone on its line or opens a comma-separated list of capitalised words."""
    out = []
    for m in _NAME_WORD.finditer(text):
        word = re.sub(r"['’]s$", "", m.group(0))
        if word.lower() in _NOT_NAMES or not any(c.isupper() for c in word):
            continue
        if not _is_tool_like(word):
            i = m.start()
            while i and text[i - 1] != "\n" and not (text[i - 1].isalnum() or text[i - 1] == "_"):
                i -= 1
            line_start = i == 0 or text[i - 1] == "\n"
            alone = line_start and _LINE_ENDS.match(text, m.end())
            opens = line_start or re.search(r"[.!?]\s", text[i : m.start()])
            if opens and not alone and (word.endswith("ly") or not _LIST_GOES_ON.match(text, m.end())):
                continue
        out.append((word, m.start(), m.start() + len(word)))
    return out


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
    flag_unknown_names: bool = Field(
        default=False,
        description="also flag capitalised or tool-like words found nowhere in the facts, even if on no word list",
    )
    strict_numbers: bool = Field(
        default=False,
        description="also require a bare number to appear next to the same noun in the facts ('500 users' vs '500 requests')",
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
        strict_numbers: bool = False,
        flag_unknown_names: bool = False,
    ) -> FactSheet:
        """One scope per source text (e.g. retrieved passages, a product spec, a ticket). Its facts are the text
        itself and its terms are the watched terms that occur in it, so a draft may only use terms and numbers
        that its source contains. Check text against all of them at once with scope '*'."""
        vocabulary, extra_terms, term_aliases = list(vocabulary), list(extra_terms), dict(term_aliases or {})
        sheet = cls(scopes={}, vocabulary=vocabulary, extra_terms=extra_terms, term_aliases=term_aliases)
        finder = TruthGuard(sheet)
        scopes = {name: Scope(terms=sorted(set(finder.terms_in(text))), facts=[text]) for name, text in sources.items()}
        return cls(
            scopes=scopes,
            vocabulary=vocabulary,
            extra_terms=extra_terms,
            term_aliases=term_aliases,
            strict_numbers=strict_numbers,
            flag_unknown_names=flag_unknown_names,
        )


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
    start: int | None = None  # character offsets of the claim inside the checked text (None for scope/schema)
    end: int | None = None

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
            set().union(*(self._links(sc) for sc in facts.scopes.values())) if facts.scopes else set(),
        )
        self._words: dict[str, set[str]] = {}
        self._numbers: dict[str, NumberFacts] = {}

    @staticmethod
    def _links(sc: Scope) -> set[str]:
        return links_in(" ".join(sc.facts)) | {_link_key(x) for x in sc.links}

    def _c(self, term: str) -> str:
        return self._canon.get(norm(term), norm(term))

    def _terms(self, sc: Scope) -> set[str]:
        return {self._c(t) for t in sc.terms}

    def _term_hits(self, text: str) -> list[tuple[str, int, int]]:
        if not self._rx:
            return []
        out = []
        for m in self._rx.finditer(text):
            t = m.group(0)
            if norm(t) not in self._vocab:  # "LLMs" -> "LLM", unless the plural itself is a term ("Kubernetes")
                t = re.sub(r"'?s$", "", t, flags=re.IGNORECASE)
            out.append((t, m.start(), m.end()))
        return out

    def terms_in(self, text: str) -> list[str]:
        return [t for t, _, _ in self._term_hits(text)]

    def _known_words(self, scope: str) -> set[str]:
        if scope not in self._words:
            names = list(self.facts.scopes) if scope == GLOBAL else [scope]
            known: set[str] = set()
            for n in names:
                sc = self.facts.scopes[n]
                known |= _words_in("\n".join((n, *sc.aliases, *sc.terms, *sc.facts)))
            self._words[scope] = known
        return self._words[scope]

    def _unknown_names(self, text: str, scope: str, taken: list[tuple[int, int]]) -> list[tuple[str, int, int]]:
        """Names in the text that the facts never mention; neighbours are joined ('Oracle Fusion' is one name)."""
        known = self._known_words(scope)
        out: list[tuple[str, int, int]] = []
        for word, start, end in _names_in(text):
            if any(start < e and s < end for s, e in taken):  # already judged as a watched term
                continue
            if word.lower() in known or all(
                p.lower() in known or p.lower() in _NOT_NAMES for p in _parts(word) if any(c.isupper() for c in p)
            ):
                continue
            if out and text[out[-1][2] : start] == " ":
                start = out.pop()[1]
            out.append((text[start:end], start, end))
        return out

    def _numbers_of(self, scope: str) -> NumberFacts:
        if scope not in self._numbers:
            scopes = self.facts.scopes.values() if scope == GLOBAL else [self.facts.scopes[scope]]
            self._numbers[scope] = _number_facts(f for sc in scopes for f in sc.facts)
        return self._numbers[scope]

    def check_text(self, text: str, scope: str, where: str = "text") -> list[Violation]:
        if scope == GLOBAL:
            terms, links = self._global
            name = GLOBAL
        else:
            name = self._scope_of.get(norm(scope))
            if name is None:
                return [Violation(kind="scope", claim=scope, where=where, reason="not a scope in the fact sheet")]
            sc = self.facts.scopes[name]
            terms, links = self._terms(sc), self._links(sc)
        nums, num_after, fact_dates = self._numbers_of(name)
        v = []
        listed = "not in the facts" if scope == GLOBAL else f"not listed for scope '{scope}'"
        in_facts = "not in the facts" if scope == GLOBAL else f"not in the facts for scope '{scope}'"
        bare = _blank_links(text)  # a link is judged once, as a link: its digits are not loose numbers
        hits = self._term_hits(bare)
        for t, start, end in hits:
            if self._c(t) not in terms:
                v.append(Violation(kind="term", claim=t, where=where, reason=listed, start=start, end=end))
        if self.facts.flag_unknown_names:
            for t, start, end in self._unknown_names(bare, name, [(s, e) for _, s, e in hits]):
                v.append(Violation(kind="name", claim=t, where=where, reason=in_facts, start=start, end=end))
        flagged: dict[str, Violation] = {}
        dates = _date_matches(bare)
        undated = _blank_dates(bare, dates)
        for nm in _number_matches(undated) + _number_word_matches(undated, bare=False):
            if nm.token in flagged:
                continue
            reason = None
            if nm.key not in nums:
                reason = in_facts
            elif (
                self.facts.strict_numbers
                and nm.after
                and num_after.get(nm.key)
                and not set(nm.after) & num_after[nm.key]
            ):
                reason = f"in the facts, but not next to '{nm.after[0]}'"
            if reason:
                flagged[nm.token] = Violation(
                    kind="number", claim=nm.token, where=where, reason=reason, start=nm.start, end=nm.end
                )
        v += [flagged[t] for t in sorted(flagged)]
        for d in dates:
            if not _date_supported(d, fact_dates):
                a, b = d.span
                v.append(Violation(kind="date", claim=text[a:b], where=where, reason=in_facts, start=a, end=b))
        for m in _LINKISH.finditer(text):
            if _link_key(m.group(0)) in links:
                continue
            shown = m.group(0).rstrip(".,;:!?")
            v.append(
                Violation(
                    kind="link",
                    claim=shown[:40],
                    where=where,
                    reason=f"link, email or phone number {in_facts}",
                    start=m.start(),
                    end=m.start() + len(shown),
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
