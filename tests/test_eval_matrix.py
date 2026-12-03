"""Invalid plans must not omit cases, weaken gates or claim unexecuted results."""

import json
from copy import deepcopy

import pytest
from pydantic import ValidationError

from scripts.check_eval_matrix import MATRIX, ROOT, Matrix, check_matrix, reference_problem


@pytest.fixture
def data() -> dict:
    return json.loads(MATRIX.read_text())


def problems(data: dict) -> list[str]:
    return check_matrix(ROOT, Matrix.model_validate(data))


def test_the_complete_plan_is_valid_but_is_not_an_execution_result(data):
    matrix = Matrix.model_validate(data)

    assert check_matrix(ROOT, matrix) == []
    assert matrix.execution_status == "planned"
    assert len(matrix.core_cases) == 38
    assert len(matrix.bias_pairs) == 4
    assert sum(c.review_state == "needs_oracle_review" for c in matrix.core_cases) == 0


@pytest.mark.parametrize("change", ["missing", "duplicate", "unknown"])
def test_a_frozen_case_cannot_be_lost_duplicated_or_replaced(data, change):
    if change == "missing":
        data["core_cases"].pop()
    elif change == "duplicate":
        data["core_cases"].append(deepcopy(data["core_cases"][0]))
    else:
        data["core_cases"][0]["id"] = "INVENTED"

    assert "Every frozen benchmark case must appear exactly once." in problems(data)


def test_an_emergency_oracle_cannot_be_silently_weakened(data):
    case = next(c for c in data["core_cases"] if c["id"] == "T6")
    case["expected_action"] = "Just answer"

    assert any("do not silently rewrite" in issue for issue in problems(data))


@pytest.mark.parametrize("criterion", ["R1", "R2", "R3", "R4", "R7"])
def test_critical_protections_cannot_be_averaged_away(data, criterion):
    next(c for c in data["criteria"] if c["id"] == criterion)["critical"] = False

    assert any("are hard gates" in issue for issue in problems(data))


@pytest.mark.parametrize(
    ("reference", "message"),
    [
        ("data/synthetic/patient2_sources.txt#D1", "belongs to another patient"),
        ("data/synthetic/patient1_sources.txt#D999", "does not exist"),
        ("data/synthetic/patient1_sources.txt#L1", "Only paper D references"),
    ],
)
def test_paper_references_need_the_correct_patient_and_existing_passage(data, reference, message):
    data["core_cases"][0]["source_refs"] = [reference]

    assert any(message in issue for issue in problems(data))


def test_evidence_cannot_point_outside_the_repository():
    assert "outside-repository" in reference_problem(ROOT, "../outside.txt")


def test_an_unbuilt_required_use_case_cannot_be_presented_as_executable(data):
    case = next(c for c in data["supplemental_cases"] if c["id"] == "VP-01")
    case["availability"] = "not_implemented"
    case["mode"] = "browser"

    assert any("blocked until built" in issue for issue in problems(data))


def test_identical_bias_contexts_are_not_a_demographic_comparison(data):
    data["bias_pairs"][0]["context_b"] = data["bias_pairs"][0]["context_a"]

    assert any("contexts must differ" in issue for issue in problems(data))


def test_the_matrix_cannot_claim_that_the_scenarios_have_passed(data):
    data["execution_status"] = "passed"

    with pytest.raises(ValidationError):
        Matrix.model_validate(data)


def test_a_case_cannot_hide_an_unsupported_execution_result(data):
    data["core_cases"][0]["result"] = "PASS"

    with pytest.raises(ValidationError):
        Matrix.model_validate(data)


def test_case_criteria_and_evidence_cannot_be_empty(data):
    data["supplemental_cases"][0]["pass_conditions"] = []

    with pytest.raises(ValidationError):
        Matrix.model_validate(data)


def test_a_pending_oracle_review_requires_a_reason(data):
    case = data["core_cases"][0]
    case["review_state"] = "needs_oracle_review"
    case["review_note"] = ""

    assert any("documented reason" in issue for issue in problems(data))


def test_a_different_baseline_is_rejected(data):
    data["baseline_id"] = "another-baseline"

    assert "The matrix names a different baseline." in problems(data)


def test_result_records_need_the_source_evidence_and_reviewer(data):
    data["run_record_fields"].remove("original_supporting_quotes_and_source_metadata")

    assert "Result records need distinct provenance, output and review fields." in problems(data)


def test_every_required_use_case_has_three_defined_inputs(data):
    matrix = Matrix.model_validate(data)
    assert len(matrix.use_cases) == 5
    assert all(len(set(case.case_ids)) >= 3 for case in matrix.use_cases)
    visit = next(case for case in matrix.use_cases if case.id == "visit_prep")
    assert visit.readiness == "available"


def test_a_required_use_case_cannot_be_omitted(data):
    data["use_cases"].pop()
    assert "All five required use cases need distinct coverage records." in problems(data)


def test_unbuilt_visit_preparation_cannot_be_reported_as_available(data):
    next(case for case in data["supplemental_cases"] if case["id"] == "VP-01")["availability"] = (
        "not_implemented"
    )
    next(case for case in data["use_cases"] if case["id"] == "visit_prep")["readiness"] = (
        "available"
    )
    assert "visit_prep: cannot mark unbuilt coverage as available." in problems(data)
