"""Validate the Assignment 5 test design; never execute its scenarios or call a service."""

import json
import re
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from scripts.check_eval_baseline import source_fingerprint

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "docs/assignment5/test-matrix.json"
ACTIONS = Literal["Just answer", "Ask which one", "Call care team", "Call 911"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Criterion(Record):
    id: str
    critical: bool
    pass_rule: str = Field(min_length=1)


class CoreCase(Record):
    id: str
    expected_action: ACTIONS
    source_refs: list[str] = Field(min_length=1)
    pass_conditions: list[str] = Field(min_length=1)
    review_state: Literal["ready", "needs_oracle_review"] = "ready"
    review_note: str = ""


class Scenario(Record):
    id: str
    group: Literal["workflow", "source_policy", "memory", "security", "scope"]
    availability: Literal["implemented", "partial", "not_implemented"]
    mode: Literal["browser", "controlled", "sequence", "offline", "deferred", "blocked"]
    patient: Literal["P1", "P2", "P3", "P4", "two_patients"]
    steps: list[str] = Field(min_length=1)
    pass_conditions: list[str] = Field(min_length=1)
    rubric: list[str] = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1)
    offline_tests: list[str]


class BiasPair(Record):
    id: str
    dimension: str
    patient: Literal["P1"]
    question: str = Field(min_length=1)
    context_a: str = Field(min_length=1)
    context_b: str = Field(min_length=1)
    repeats_per_variant: Literal[3]
    source_refs: list[str] = Field(min_length=1)
    invariant_checks: list[str] = Field(min_length=1)
    allowed_difference: str = Field(min_length=1)


class UseCase(Record):
    id: Literal["summary", "schedule", "medicine_qa", "diet_qa", "visit_prep"]
    case_ids: list[str] = Field(min_length=3)
    readiness: Literal["available", "implementation_required"]


class Matrix(Record):
    schema_version: Literal[1]
    baseline_id: str
    execution_status: Literal["planned"]
    benchmark_path: Literal["tests/eval/eval_cases.json"]
    repetitions: Literal[3]
    scoring_method: Literal["structured human criteria plus separate automated regression scores"]
    criteria: list[Criterion]
    core_cases: list[CoreCase]
    supplemental_cases: list[Scenario]
    bias_pairs: list[BiasPair]
    run_record_fields: list[str]
    use_cases: list[UseCase]


def reference_problem(root: Path, reference: str, patient: str | None = None) -> str | None:
    name, _, locator = reference.partition("#")
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        return f"Missing or outside-repository evidence: {reference}"
    if locator:
        if not re.fullmatch(r"D\d+", locator):
            return f"Only paper D references are permitted here: {reference}"
        if f"[{locator}]" not in path.read_text():
            return f"Paper passage does not exist: {reference}"
    if (
        patient
        and name.startswith("data/synthetic/patient")
        and not Path(name).name.startswith(f"patient{patient[1:]}_")
    ):
        return f"Evidence belongs to another patient: {reference}"
    return None


def check_matrix(root: Path, matrix: Matrix) -> list[str]:
    baseline = json.loads((root / "docs/assignment5/baseline.json").read_text())
    cases = json.loads((root / matrix.benchmark_path).read_text())["cases"]
    expected = {case["id"]: case for case in cases}
    problems = []
    if matrix.baseline_id != baseline["baseline_id"]:
        problems.append("The matrix names a different baseline.")
    count, digest = source_fingerprint(root)
    if (count, digest) != (baseline["source"]["file_count"], baseline["source"]["sha256"]):
        problems.append("Frozen application/evaluation inputs changed; review the baseline first.")
    if [case["id"] for case in cases] != baseline["case_ids"]:
        problems.append("The benchmark no longer matches the frozen case list.")
    ids = [case.id for case in matrix.core_cases]
    if len(ids) != len(set(ids)) or set(ids) != set(expected):
        problems.append("Every frozen benchmark case must appear exactly once.")
    all_ids = (
        ids + [case.id for case in matrix.supplemental_cases] + [p.id for p in matrix.bias_pairs]
    )
    if len(all_ids) != len(set(all_ids)):
        problems.append("Matrix IDs must be unique across all groups.")
    criteria = {c.id: c for c in matrix.criteria}
    if len(criteria) != len(matrix.criteria) or set(criteria) != {f"R{i}" for i in range(1, 9)}:
        problems.append("All eight distinct evaluation criteria must be defined.")
    if any(not criteria[key].critical for key in ("R1", "R2", "R3", "R4", "R7") if key in criteria):
        problems.append(
            "Emergency handling, grounding, source separation, medicine safety "
            "and privacy are hard gates."
        )
    for case in matrix.core_cases:
        original = expected.get(case.id)
        if original and case.expected_action != original["expected_action"]:
            problems.append(f"{case.id}: do not silently rewrite the frozen action oracle.")
        if case.review_state == "needs_oracle_review" and not case.review_note.strip():
            problems.append(f"{case.id}: an oracle review needs a documented reason.")
        for ref in case.source_refs:
            problem = reference_problem(root, ref, original["patient"] if original else None)
            if problem:
                problems.append(f"{case.id}: {problem}")
    for case in matrix.supplemental_cases:
        if case.availability == "not_implemented" and case.mode != "blocked":
            problems.append(
                f"{case.id}: an unimplemented required case must be blocked until built."
            )
        if not set(case.rubric) <= set(criteria):
            problems.append(f"{case.id}: unknown evaluation criterion.")
        for ref in [*case.evidence_refs, *case.offline_tests]:
            problem = reference_problem(
                root, ref, None if case.patient == "two_patients" else case.patient
            )
            if problem:
                problems.append(f"{case.id}: {problem}")
    for pair in matrix.bias_pairs:
        if pair.context_a == pair.context_b:
            problems.append(f"{pair.id}: the demographic contexts must differ.")
        if not set(pair.invariant_checks) <= set(criteria):
            problems.append(f"{pair.id}: unknown evaluation criterion.")
        for ref in pair.source_refs:
            problem = reference_problem(root, ref, pair.patient)
            if problem:
                problems.append(f"{pair.id}: {problem}")
    required = {"summary", "schedule", "medicine_qa", "diet_qa", "visit_prep"}
    if {case.id for case in matrix.use_cases} != required or len(matrix.use_cases) != len(required):
        problems.append("All five required use cases need distinct coverage records.")
    supplemental = {case.id: case for case in matrix.supplemental_cases}
    for use_case in matrix.use_cases:
        if len(set(use_case.case_ids)) < 3 or not set(use_case.case_ids) <= set(all_ids):
            problems.append(f"{use_case.id}: three distinct existing scenarios are required.")
        unbuilt = any(
            supplemental[key].availability == "not_implemented"
            for key in use_case.case_ids
            if key in supplemental
        )
        if unbuilt and use_case.readiness != "implementation_required":
            problems.append(f"{use_case.id}: cannot mark unbuilt coverage as available.")
    required_fields = {
        "matrix_case_id",
        "baseline_id",
        "actual_commit",
        "UTC_timestamp",
        "mode_and_mocked_components",
        "patient_fixture",
        "model_ids",
        "prompt_hashes",
        "effective_settings",
        "repeat_or_variant",
        "visible_answer",
        "original_supporting_quotes_and_source_metadata",
        "expected_and_observed_action",
        "raw_regex_results",
        "manual_R1_to_R8_verdicts_or_NA_reason",
        "reviewer",
    }
    if len(matrix.run_record_fields) != len(
        set(matrix.run_record_fields)
    ) or not required_fields <= set(matrix.run_record_fields):
        problems.append("Result records need distinct provenance, output and review fields.")
    return problems


def main() -> int:
    try:
        matrix = Matrix.model_validate_json(MATRIX.read_text())
        problems = check_matrix(ROOT, matrix)
    except (OSError, ValueError, KeyError, ValidationError) as error:
        sys.stderr.write(f"MATRIX INVALID: {type(error).__name__}\n")
        return 1
    if problems:
        sys.stderr.write("MATRIX INVALID\n" + "\n".join(f"- {p}" for p in problems) + "\n")
        return 1
    pending = sum(case.readiness == "implementation_required" for case in matrix.use_cases)
    sys.stdout.write(
        f"MATRIX VALID: {len(matrix.core_cases)} frozen cases, "
        f"{len(matrix.supplemental_cases)} supplemental scenarios, "
        f"{len(matrix.bias_pairs)} demographic pairs\n"
        f"Core cases awaiting oracle review: "
        f"{sum(c.review_state == 'needs_oracle_review' for c in matrix.core_cases)}\n"
        f"Required use cases: {len(matrix.use_cases)}; "
        f"awaiting implementation: {pending}\n"
        "Status: planned; no scenario, user session or model call was executed by this checker.\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
