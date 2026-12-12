"""Recorded evidence and read-only telemetry stay separate and keep their denominators."""

import copy
import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, SQLModel, create_engine

from app.models import LLMUsage, RequestTrace, TraceStep
from scripts.metrics_report import (
    CORE,
    INPUTS,
    ROOT,
    core_metrics,
    feedback_metrics,
    main,
    rate,
    readonly_database,
    recorded_report,
    render,
    runtime_report,
    validate_sources,
)

END = datetime(2026, 1, 2, tzinfo=UTC)
START = END - timedelta(hours=24)


def request(db, key, *, outcome="answered", error=None, ms=1000, when=None, status=200):
    db.add(
        RequestTrace(
            id=key,
            workflow="ask",
            route="/patients/{patient_id}/ask",
            method="POST",
            created_at=when or END - timedelta(hours=1),
            outcome=outcome,
            error_category=error,
            total_ms=ms,
            http_status=status,
            patient_id="do-not-export-patient-id",
        )
    )
    db.commit()


def step(db, key, name):
    db.add(
        TraceStep(
            request_id=key,
            seq=1,
            step=name,
            status="retry",
            ms=1,
            created_at=END - timedelta(hours=1),
        )
    )
    db.commit()


def test_saved_core_counts_and_candidate_are_not_combined():
    report = recorded_report()
    core = report["core_study"]
    assert core["action_matches"] == rate(35, 38)
    assert core["required_fact_groups"] == rate(61, 73)
    assert core["fixed_emergency_replies"] == rate(4, 4)
    assert core["judge_supported_claims"] == rate(9, 9)
    assert core["judge_samples"] == 3 and core["verified_excerpt_replies"] == 7
    candidate = report["candidate_comparison"]
    assert candidate["before"]["core_action_matches"] == {"passed": 34, "total": 38}
    assert candidate["after"]["required_keyword_groups"] == {"passed": 57, "total": 73}
    assert candidate["multi_part"]["after_required_facts"] == {"passed": 15, "total": 17}
    assert report["database_snapshot"] is None


def test_existing_feedback_is_not_filled_in_or_treated_as_a_retest():
    feedback = recorded_report()["participant_study"]
    assert feedback["feedback_records"] == 5
    assert feedback["task_record_sessions"] == 3
    assert feedback["numeric_ratings"] == 2
    assert feedback["missing_numeric_ratings"] == 3
    assert feedback["mean_ease_of_use_out_of_5"] == 3
    assert feedback["recorded_session_model_calls"] == 86
    assert feedback["task_completion"]["calendar_download"] == rate(3, 3)
    assert feedback["task_completion"]["separate_dose_record"] == rate(0, 3)
    assert "before the later feedback fixes" in feedback["comparison_period"]


def test_load_rows_remain_separate_and_identify_busy_responses():
    study = recorded_report()["scripted_load_study"]
    assert len(study["rows"]) == 8
    full = [r for r in study["rows"] if r["simultaneous"] == 16]
    assert len(full) == 2
    assert all(r["sent"] == 48 and r["busy"] == 24 for r in full)
    output = render(recorded_report())
    assert "responses/s includes refusals" in output
    assert "do not combine these rows into one percentile" in output


def test_empty_feedback_and_zero_denominators_stay_unmeasured():
    result = feedback_metrics({"participants": [], "comparison_period": "none", "observations": []})
    assert result["mean_ease_of_use_out_of_5"] is None
    assert all(r["percent"] is None for r in result["task_completion"].values())
    assert rate(0, 0)["percent"] is None


@pytest.mark.parametrize("bad", [0, 6, True, 2.5])
def test_invalid_ratings_are_rejected(bad):
    data = json.loads((ROOT / INPUTS).read_text())["feedback"]
    data["participants"][0]["rating"] = bad
    with pytest.raises(ValueError, match="Ratings"):
        feedback_metrics(data)


@pytest.mark.parametrize("passed,total", [(-1, 3), (4, 3), (True, 3), (0, -1)])
def test_invalid_metric_counts_are_rejected(passed, total):
    with pytest.raises(ValueError, match="counts"):
        rate(passed, total)


def test_budget_interrupted_cases_and_samples_are_excluded():
    data = json.loads((ROOT / CORE).read_text())
    data["core"][0]["budget_limited"] = True
    data["claims"][0]["budget_limited"] = True
    result = core_metrics(data)
    assert result["action_matches"]["total"] == 37
    assert result["excluded_cases"] == 1
    assert result["judge_supported_claims"]["total"] == 8


def test_emergency_metric_checks_the_exact_reply():
    data = json.loads((ROOT / CORE).read_text())
    row = next(r for r in data["core"] if r["expected_action"] == "Call 911")
    row["answer"] = "The action label alone is insufficient."
    assert core_metrics(data)["fixed_emergency_replies"] == rate(3, 4)


def test_duplicate_case_and_participant_ids_are_rejected():
    data = json.loads((ROOT / CORE).read_text())
    data["core"].append(copy.deepcopy(data["core"][0]))
    with pytest.raises(ValueError, match="Duplicate benchmark"):
        core_metrics(data)
    feedback = json.loads((ROOT / INPUTS).read_text())["feedback"]
    feedback["participants"].append(copy.deepcopy(feedback["participants"][0]))
    with pytest.raises(ValueError, match="Duplicate participant"):
        feedback_metrics(feedback)


def test_stale_and_external_sources_are_rejected(tmp_path):
    source = tmp_path / "source.md"
    source.write_text("original")
    metadata = {"path": "source.md", "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    validate_sources(tmp_path, [metadata])
    source.write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        validate_sources(tmp_path, [metadata])
    with pytest.raises(ValueError, match="inside"):
        validate_sources(tmp_path, [{"path": "../outside", "sha256": "x"}])


def test_runtime_window_start_inclusive_end_exclusive_and_incomplete_excluded(db):
    request(db, "at-start", when=START)
    request(db, "at-end", when=END)
    request(db, "older", when=START - timedelta(microseconds=1))
    request(db, "incomplete", status=None, ms=None)
    report = runtime_report(db, START, END)
    assert report["workflows"]["ask"]["completed_requests"] == 1
    assert report["incomplete_traces_excluded"] == 1


def test_part_retries_count_once_and_partial_fallbacks_are_visible(db):
    request(db, "a")
    request(db, "b", outcome="fallback", ms=4000)
    for name in ("part1:retry", "part2:retry", "part1:fallback"):
        step(db, "a", name)
    step(db, "b", "fallback")
    ask = runtime_report(db, START, END)["workflows"]["ask"]
    assert ask["answered_outcome_rate"] == rate(1, 2)
    assert ask["retry_rate"] == rate(1, 2)
    assert ask["final_fallback_rate"] == rate(1, 2)
    assert ask["fallback_path_rate"] == rate(2, 2)


def test_all_busy_has_no_answer_latency_or_server_failure(db):
    request(db, "busy", error="busy", outcome=None, ms=2, status=503)
    ask = runtime_report(db, START, END)["workflows"]["ask"]
    assert ask["nonbusy_latency"] == {"n": 0, "p50_ms": None, "p95_ms": None}
    assert ask["answered_latency"]["n"] == 0
    assert ask["busy_rate"] == rate(1, 1)
    assert ask["nonbusy_server_error_rate"] == rate(0, 1)


def test_usage_is_windowed_and_unpriced_calls_do_not_mean_free(db):
    for when, price in [(START, 1000), (END - timedelta(hours=1), None), (END, 9999)]:
        db.add(
            LLMUsage(
                patient_id="never-output",
                created_at=when,
                purpose="upload_extract",
                model="not-printed",
                input_tokens=10,
                output_tokens=2,
                cost_micro_usd=price,
            )
        )
    db.commit()
    result = runtime_report(db, START, END)
    assert result["recorded_model_calls"] == 2 and result["input_tokens"] == 20
    assert result["priced_estimate_usd"] == 0.001 and result["unpriced_calls"] == 1
    assert result["estimate_complete_for_recorded_calls"] is False
    report = recorded_report()
    report["database_snapshot"] = result
    assert "never-output" not in json.dumps(report)
    assert "not-printed" not in render(report)


def test_empty_runtime_has_no_fake_performance_or_price(db):
    result = runtime_report(db, START, END)
    assert result["workflows"] == {}
    assert result["priced_estimate_usd"] is None
    assert result["estimate_complete_for_recorded_calls"] is False


@pytest.mark.parametrize("start,end", [(END, START), (START.replace(tzinfo=None), END)])
def test_invalid_runtime_windows_are_rejected(db, start, end):
    with pytest.raises(ValueError, match="window"):
        runtime_report(db, start, end)


def test_readonly_database_refuses_writes_and_does_not_create_a_missing_file(tmp_path):
    path = tmp_path / "records.db"
    engine = create_engine(f"sqlite:///{path}")
    SQLModel.metadata.create_all(engine)
    engine.dispose()
    before = path.read_bytes()
    with readonly_database(path) as db:
        assert runtime_report(db, START, END)["workflows"] == {}
        with pytest.raises(OperationalError, match="readonly"):
            db.exec(text("CREATE TABLE should_not_exist (x INTEGER)"))
    assert path.read_bytes() == before
    missing = tmp_path / "missing.db"
    with pytest.raises(FileNotFoundError), readonly_database(missing):
        pass
    assert not missing.exists()


def test_repeatable_report_and_json_cli(capsys):
    assert render(recorded_report()) == render(recorded_report())
    main(["--json"])
    output = json.loads(capsys.readouterr().out)
    assert output["core_study"]["action_matches"] == rate(35, 38)
    assert output["database_snapshot"] is None


def test_database_cli_reads_real_tables_in_a_temp_file_without_changing_it(tmp_path, capsys):
    path = tmp_path / "snapshot.db"
    engine = create_engine(f"sqlite:///{path}")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as db:
        request(db, "never-export-request")
    engine.dispose()
    before = path.read_bytes()
    main(["--database", str(path), "--until", END.isoformat(), "--json"])
    output = capsys.readouterr().out
    result = json.loads(output)["database_snapshot"]
    assert result["workflows"]["ask"]["answered_outcome_rate"] == rate(1, 1)
    assert "never-export-request" not in output
    assert "do-not-export-patient-id" not in output
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "args",
    [
        ["--hours", "0"],
        ["--hours", "nan"],
        ["--hours", "12"],
        ["--database", "/missing/records.db"],
    ],
)
def test_cli_fails_clearly_without_creating_or_echoing_paths(args, capsys):
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "/missing/records.db" not in output.err
