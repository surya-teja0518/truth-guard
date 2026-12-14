from pathlib import Path

import pytest
from pydantic import ValidationError

from truth_guard import GLOBAL, Claim, Draft, FactSheet, Scope, TruthGuard, guarded, numbers_in
from truth_guard.cli import main

EX = Path(__file__).parent.parent / "examples"

FACTS = FactSheet(
    scopes={
        "acme": Scope(
            aliases=["Acme Corp"],
            terms=["Python", "Kafka", "Postgres"],
            facts=["Reduced batch runtime by 40% across 12 pipelines.", "Moved 2 TB+ of data."],
        ),
        "globex": Scope(terms=["Spark", "Airflow"], facts=["Scheduled 300 DAGs.", "Saved 15–20 hours per week."]),
    },
    term_aliases={"PostgreSQL": ["Postgres"]},
)
G = TruthGuard(FACTS)


def kinds(text, scope):
    return [(v.kind, v.claim) for v in G.check_text(text, scope)]


def test_supported_claim_passes():
    assert kinds("Reduced batch runtime by 40% across 12 pipelines using Python and Kafka.", "acme") == []


def test_term_from_another_scope_is_flagged():
    # Kafka is true at acme, not at globex: moving a skill between employers is the classic resume hallucination.
    assert kinds("Streamed events with Kafka.", "globex") == [("term", "Kafka")]


def test_unknown_term_is_flagged_even_if_never_in_the_facts():
    assert kinds("Built dashboards in Tableau.", "acme") == [("term", "Tableau")]


def test_number_not_in_scope_is_flagged():
    assert kinds("Reduced runtime by 45%.", "acme") == [("number", "45%")]


def test_number_true_elsewhere_is_still_flagged_for_this_scope():
    assert kinds("Scheduled 300 DAGs with Python.", "acme") == [("number", "300")]


def test_number_formats_normalise():
    assert numbers_in("Moved 2 TB+ and 1,200 rows") == {"2tb+", "1200"}
    assert kinds("Moved 2TB+ of data.", "acme") == []


def test_ranges_and_hours():
    assert kinds("Saved 15–20 hours per week with Airflow.", "globex") == []
    assert kinds("Saved 20–30 hours per week.", "globex") == [("number", "20"), ("number", "30hours")]


def test_alias_spellings_and_plurals():
    assert kinds("Tuned PostgreSQL and Postgres queries.", "acme") == []
    assert kinds("Wrote Python's tooling.", "acme") == []


def test_scope_aliases_and_unknown_scope():
    assert kinds("Used Kafka.", "Acme Corp") == []
    assert kinds("Used Kafka.", "initech") == [("scope", "initech")]


def test_global_scope_allows_anything_in_the_sheet():
    assert kinds("Python, Spark and Airflow; 40% faster.", GLOBAL) == []
    assert kinds("Python and Rust.", GLOBAL) == [("term", "Rust")]


@pytest.mark.parametrize(
    "planted", ["https://evil.example/x", "www.evil.example", "hr@evil.example", "+91 98765 43210"]
)
def test_links_emails_phones_are_flagged(planted):
    assert "link" in [k for k, _ in kinds(f"Contact {planted} now.", "acme")]


def test_word_boundaries():
    assert kinds("Used a sparkline in a spreadsheet.", "acme") == []  # not "Spark"


def test_check_draft_labels_where():
    v = G.check(Draft(claims=[Claim(scope="acme", text="Kafka"), Claim(scope="globex", text="Kafka")]))
    assert [x.where for x in v] == ["claims[1] (globex)"]


def test_guarded_retries_with_feedback_then_passes():
    seen = []

    def gen(feedback):
        seen.append(list(feedback))
        if not feedback:
            return {"claims": [{"scope": "globex", "text": "Streamed with Kafka."}]}
        return {"claims": [{"scope": "globex", "text": "Scheduled 300 DAGs in Airflow."}]}

    out = guarded(gen, G)
    assert out.status == "passed" and out.attempts == 2
    assert seen[0] == [] and "Kafka" in seen[1][0]


def test_guarded_rejects_after_max_retries():
    out = guarded(lambda fb: {"claims": [{"scope": "acme", "text": "99% faster"}]}, G, max_retries=2)
    assert out.status == "rejected" and out.attempts == 3 and out.draft is None
    assert out.violations[0].kind == "number"


def test_guarded_survives_bad_output_and_errors():
    calls = iter([{"nope": 1}, RuntimeError("secret-key-in-message"), {"claims": []}])

    def gen(feedback):
        r = next(calls)
        if isinstance(r, Exception):
            raise r
        return r

    out = guarded(gen, G)
    assert out.status == "passed" and out.attempts == 3


def test_generator_error_never_leaks_its_message():
    def boom(_):
        raise RuntimeError("Authorization: Bearer sk-123")

    out = guarded(boom, G, max_retries=0)
    assert "sk-123" not in out.model_dump_json() and out.violations[0].claim == "RuntimeError"


def test_fact_sheet_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        FactSheet.model_validate({"scopes": {}, "oops": 1})


def test_cli_on_examples(capsys):
    assert main(["check", str(EX / "facts.yaml"), str(EX / "draft.yaml")]) == 1
    out = capsys.readouterr().out
    for expected in ("term: 'Kafka'", "number: '45%'", "link: 'https://evil.example'", "3 unsupported"):
        assert expected in out
    assert "Databricks" not in out  # global scope: Databricks is in the sheet (harbor-analytics)


def test_cli_bad_input_exits_2(tmp_path, capsys):
    bad = tmp_path / "f.yaml"
    bad.write_text("scopes: [not, a, mapping]")
    assert main(["check", str(bad), str(EX / "draft.yaml")]) == 2


def test_cli_refuses_yaml_python_tags(tmp_path):
    evil = tmp_path / "f.yaml"
    evil.write_text("!!python/object/apply:os.system ['echo pwned']")
    assert main(["check", str(evil), str(EX / "draft.yaml")]) == 2


# ---- 0.2: sources, links from facts, vocabularies, check-text ----

from truth_guard import VOCABULARIES, links_in

SOURCES = {
    "notes": "Orbit 3.2 adds PostgreSQL 16 support and cuts cold-start time by 35%. Docs: https://docs.orbit.example/3.2",
    "faq": "The Kafka connector batches up to 500 events per request.",
}


def test_from_sources_builds_one_scope_per_source_with_its_own_terms():
    sheet = FactSheet.from_sources(SOURCES)
    assert sheet.scopes["notes"].terms == ["PostgreSQL"] and sheet.scopes["faq"].terms == ["Kafka"]
    g = TruthGuard(sheet)
    assert g.check_text("Supports PostgreSQL 16; Kafka batches 500 events.", GLOBAL) == []
    assert [(v.kind, v.claim) for v in g.check_text("Kafka batches 500 events.", "notes")] == [
        ("term", "Kafka"),
        ("number", "500"),
    ]


def test_rag_answer_with_invented_term_number_and_email():
    g = TruthGuard(FactSheet.from_sources(SOURCES))
    out = [
        (v.kind, v.claim) for v in g.check_text("Supports MySQL; cold start 50% faster. Mail sales@x.example.", GLOBAL)
    ]
    assert out == [("term", "MySQL"), ("number", "50%"), ("link", "sales@x.example")]


def test_links_in_the_facts_or_listed_are_allowed_others_are_not():
    g = TruthGuard(FactSheet.from_sources(SOURCES))
    assert g.check_text("Read https://docs.orbit.example/3.2/ for details.", GLOBAL) == []
    assert [v.kind for v in g.check_text("Read https://evil.example now.", GLOBAL)] == ["link"]
    sheet = FactSheet(scopes={"a": Scope(links=["+91 98765 43210"], facts=[])})
    assert TruthGuard(sheet).check_text("Call +91-98765-43210.", "a") == []
    assert links_in("Mail A@B.example. Or https://x.example/") == {"a@b.example", "https://x.example"}


def test_planted_link_still_rejected_when_facts_have_none():
    # 0.1 behaviour kept: a hand-written fact sheet without links rejects every link.
    assert [v.kind for v in G.check_text("See https://evil.example", "acme")] == ["link"]


def test_vocabulary_none_watches_only_your_terms():
    sheet = FactSheet(vocabulary=["none"], extra_terms=["Orbit"], scopes={"a": Scope(terms=[], facts=["x"])})
    out = [(v.kind, v.claim) for v in TruthGuard(sheet).check_text("Orbit runs on Kafka.", "a")]
    assert out == [("term", "Orbit")]  # Kafka is not watched without the tech list
    assert "tech" in VOCABULARIES


def test_unknown_vocabulary_is_an_error():
    with pytest.raises(ValidationError):
        FactSheet(vocabulary=["medicine"], scopes={})


def test_cli_check_text(capsys):
    rag = EX / "rag"
    assert main(["check-text", str(rag / "answer.txt"), "--source", str(rag / "source.txt")]) == 1
    out = capsys.readouterr().out
    assert "MySQL" in out and "50%" in out and "sales@orbit.example" in out and "docs.orbit" not in out
    assert main(["check-text", str(rag / "source.txt"), "--source", str(rag / "source.txt")]) == 0
    assert main(["check-text", str(rag / "missing.txt"), "--source", str(rag / "source.txt")]) == 2
