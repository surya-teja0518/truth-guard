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
