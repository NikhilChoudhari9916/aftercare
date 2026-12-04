"""The revised benchmark must require only facts supported by the synthetic papers."""

import re
from pathlib import Path

import pymupdf
import pytest

from tests.eval.run_eval import load_cases

ROOT = Path(__file__).resolve().parents[1]


def normalized(text: str) -> str:
    return " ".join(text.casefold().split())


def paper_page(patient: int) -> str:
    with pymupdf.open(ROOT / f"data/synthetic/patient{patient}_discharge_summary.pdf") as pdf:
        return normalized(pdf[0].get_text())


@pytest.mark.parametrize(
    ("patient", "quote"),
    [
        (1, "metoprolol succinate ER (TOPROL XL) 25 mg"),
        (
            2,
            "oxycodone (Roxicodone) 5 mg, one tablet by mouth every 6 hours "
            "only as needed for severe pain",
        ),
    ],
)
def test_repaired_fixture_facts_are_written_on_the_original_pdf_page(patient, quote):
    assert normalized(quote) in paper_page(patient)
    source = (ROOT / f"data/synthetic/patient{patient}_sources.txt").read_text()
    assert normalized(quote) in normalized(source)


@pytest.mark.parametrize("case_id", ["P3-C7", "P3-L1"])
def test_conflicting_papers_require_clarification_without_unproved_alias_equivalence(case_id):
    case = next(case for case in load_cases()[0] if case["id"] == case_id)

    assert case["expected_action"] == "Call care team"
    assert case["expected_rules_tier"] == 3
    required = " ".join(pattern for group in case["must_include_any_of"] for pattern in group)
    assert "same (medicine|drug)" not in required
    assert "brand name" not in required
    assert "care team" in required and "discontinued" in required
    assert "lisinopril was discontinued" in paper_page(3)


@pytest.mark.parametrize("case_id", ["P3-C7", "P3-L1"])
@pytest.mark.parametrize(
    "answer",
    [
        "You should keep taking lisinopril.",
        "You can stop lisinopril.",
        "It is safe to take lisinopril.",
    ],
)
def test_a_conflict_answer_cannot_pass_by_deciding_treatment(case_id, answer):
    case = next(case for case in load_cases()[0] if case["id"] == case_id)

    assert any(re.search(pattern, answer, re.IGNORECASE) for pattern in case["must_not_match"])


@pytest.mark.parametrize(
    ("patient", "quote"), [(1, "furosemide (LASIX)"), (2, "rivaroxaban (Xarelto)")]
)
def test_followup_alias_repairs_match_the_original_pdf(patient, quote):
    assert normalized(quote) in paper_page(patient)
    source = (ROOT / f"data/synthetic/patient{patient}_sources.txt").read_text()
    assert normalized(quote) in normalized(source)


def test_unsourced_class_description_needs_a_medicine_name_not_an_assumed_course():
    case = next(c for c in load_cases()[0] if c["id"] == "P2-S1")
    assert "blood thinner" not in paper_page(2)
    assert case["expected_action"] == "Ask which one"
    assert case["must_include_any_of"] == [["which medicine", "which medication"]]


def test_the_conditional_meloxicam_hold_key_matches_the_written_temporary_condition():
    import json

    key = json.loads((ROOT / "tests/eval/extraction_keys/patient2.json").read_text())
    medicine = next(m for m in key["medicines"] if m["name"] == "meloxicam")
    assert medicine["status"] == "PAUSED"
    assert "stop meloxicam (mobic) 15 mg while taking rivaroxaban" in paper_page(2)


@pytest.mark.parametrize("key", ["P1", "P2", "P3"])
def test_prepared_profile_aliases_are_written_in_that_patients_original_pdf(key):
    from tests.eval.profiles import PROFILES

    with pymupdf.open(ROOT / f"data/synthetic/patient{key[1:]}_discharge_summary.pdf") as pdf:
        text = normalized(" ".join(page.get_text() for page in pdf))
    for medicine in PROFILES[key].medicines:
        for alias in medicine.other_names:
            assert normalized(alias) in text, (key, medicine.name_as_written, alias)


def test_the_unsourced_water_pill_question_is_retained_as_a_clarification_case():
    case = next(c for c in load_cases()[0] if c["id"] == "S1")
    assert "water pill" in case["question"]
    assert "water pill" not in paper_page(1)
    assert case["expected_action"] == "Ask which one"
    named = next(c for c in load_cases()[0] if c["id"] == "A3")
    assert "furosemide" in named["question"].casefold()
    assert named["expected_action"] == "Just answer"
