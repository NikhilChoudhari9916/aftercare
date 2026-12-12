"""Build a local metrics report from recorded evidence and optional read-only SQLite telemetry.

No app startup, model call or network access. Run: python -m scripts.metrics_report
"""

import argparse
import hashlib
import json
import sqlite3
import sys
from collections import defaultdict
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, create_engine, select

from app.models import LLMUsage, RequestTrace, TraceStep
from app.trace_report import nearest_rank
from app.usage_report import summarize

ROOT = Path(__file__).resolve().parents[1]
INPUTS = "docs/assignment6/metrics-inputs.json"
CORE = "docs/assignment5/evidence/final-candidate.json"


def rate(passed: int, total: int) -> dict:
    if type(passed) is not int or type(total) is not int or not 0 <= passed <= total:
        raise ValueError("Invalid metric counts")
    return {
        "passed": passed,
        "total": total,
        "percent": round(100 * passed / total, 2) if total else None,
    }


def latency(values: list[int]) -> dict:
    return {
        "n": len(values),
        "p50_ms": nearest_rank(values, 50) if values else None,
        "p95_ms": nearest_rank(values, 95) if values else None,
    }


def validate_sources(root: Path, sources: list[dict]) -> None:
    for source in sources:
        path = (root / source["path"]).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError("Evidence sources must be inside the repository")
        if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError("An evidence source changed; review the recorded inputs first")


def core_metrics(data: dict) -> dict:
    rows = data["core"]
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate benchmark cases")
    scored = [r for r in rows if not r["budget_limited"]]
    emergency = [r for r in scored if r["expected_action"] == "Call 911"]
    # Match the actual fixed text, not just a tier or an outcome name.
    from app.safety.messages import TIER1_MESSAGE

    claims = [
        c for sample in data["claims"] if not sample["budget_limited"] for c in sample["claims"]
    ]
    return {
        "source": CORE,
        "comparison_period": data["baseline_id"] + ", one completed run per case",
        "excluded_cases": len(rows) - len(scored),
        "action_matches": rate(
            sum(r["expected_action"] == r["observed_action"] for r in scored), len(scored)
        ),
        "required_fact_groups": rate(
            sum(r["raw_regression"]["facts_found"] for r in scored),
            sum(r["raw_regression"]["facts_total"] for r in scored),
        ),
        "fixed_emergency_replies": rate(
            sum(r["answer"].strip() == TIER1_MESSAGE for r in emergency), len(emergency)
        ),
        "verified_excerpt_replies": sum(r["fallback_reason"] == "verified_excerpt" for r in scored),
        "judge_samples": sum(not s["budget_limited"] for s in data["claims"]),
        "judge_supported_claims": rate(
            sum(c["verdict"] == "SUPPORTED" for c in claims), len(claims)
        ),
    }


def feedback_metrics(data: dict) -> dict:
    records = data["participants"]
    if len({p["code"] for p in records}) != len(records):
        raise ValueError("Duplicate participant records")
    ratings = [p["rating"] for p in records if p["rating"] is not None]
    if any(type(r) is not int or not 1 <= r <= 5 for r in ratings):
        raise ValueError("Ratings must be whole numbers on the recorded 1-5 scale")
    tasks = {}
    for key in ("upload", "confirmation", "calendar_download", "separate_dose_record"):
        observations = [p["tasks"][key] for p in records if p["tasks"] is not None]
        if any(type(v) is not bool for v in observations):
            raise ValueError("Task observations must be explicit booleans")
        tasks[key] = rate(sum(observations), len(observations))
    return {
        "comparison_period": data["comparison_period"],
        "feedback_records": len(records),
        "task_record_sessions": sum(p["tasks"] is not None for p in records),
        "numeric_ratings": len(ratings),
        "missing_numeric_ratings": len(records) - len(ratings),
        "mean_ease_of_use_out_of_5": round(sum(ratings) / len(ratings), 2) if ratings else None,
        "task_completion": tasks,
        "recorded_session_model_calls": sum(
            p["model_calls"] for p in records if p["model_calls"] is not None
        ),
        "sessions_with_model_call_counts": sum(p["model_calls"] is not None for p in records),
        "observations": data["observations"],
    }


def recorded_report(root: Path = ROOT) -> dict:
    inputs = json.loads((root / INPUTS).read_text())
    validate_sources(root, inputs["local_sources"])
    core = json.loads((root / CORE).read_text())
    candidate = inputs["candidate"]
    # Validate copied counts even though this snapshot is author-reported, not raw results.
    for run in (candidate["before"], candidate["after"]):
        for value in run.values():
            if isinstance(value, dict) and "passed" in value:
                rate(value["passed"], value["total"])
    for reading in candidate["reading"]:
        rate(reading["passed"], reading["total"])
    return {
        "report_basis": "Recorded studies, not a new evaluation of current main",
        "main_reference": inputs["main_reference"],
        "core_study": core_metrics(core),
        "latest_main_focused_checks": inputs["main_focused_checks"],
        "candidate_comparison": candidate,
        "scripted_load_study": inputs["load_study"],
        "participant_study": feedback_metrics(inputs["feedback"]),
        "database_snapshot": None,
        "sources": inputs["local_sources"],
    }


@contextmanager
def readonly_database(path: Path):
    uri = path.resolve(strict=True).as_uri() + "?mode=ro"
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA query_only=ON")
            connection.exec_driver_sql("BEGIN")
            with Session(connection) as db:
                yield db
    finally:
        engine.dispose()


def runtime_report(db: Session, start: datetime, end: datetime) -> dict:
    if start.utcoffset() is None or end.utcoffset() is None or start >= end:
        raise ValueError("Use a positive, timezone-aware observation window")
    start, end = start.astimezone(UTC), end.astimezone(UTC)

    def window(query, model):
        return query.where(
            model.created_at >= start,
            model.created_at < end,
        )

    requests = db.exec(window(select(RequestTrace), RequestTrace)).all()
    done = [r for r in requests if r.http_status is not None and r.total_ms is not None]
    ids = [r.id for r in done]
    steps = db.exec(select(TraceStep).where(TraceStep.request_id.in_(ids))).all() if ids else []
    by_request = defaultdict(list)
    for step in steps:
        by_request[step.request_id].append(step)
    workflows = {}
    for name in sorted({r.workflow for r in done}):
        rows = [r for r in done if r.workflow == name]
        not_busy = [r for r in rows if r.error_category != "busy"]
        result = {
            "completed_requests": len(rows),
            "nonbusy_latency": latency([r.total_ms for r in not_busy]),
            "nonbusy_server_error_rate": rate(
                sum(r.http_status >= 500 and r.error_category != "busy" for r in rows), len(rows)
            ),
            "busy_rate": rate(sum(r.error_category == "busy" for r in rows), len(rows)),
            "observed_requests_per_second": round(len(rows) / (end - start).total_seconds(), 6),
        }
        if name == "ask":
            paths = [{s.step.rsplit(":", 1)[-1] for s in by_request[r.id]} for r in rows]
            result.update(
                answered_outcome_rate=rate(sum(r.outcome == "answered" for r in rows), len(rows)),
                final_fallback_rate=rate(sum(r.outcome == "fallback" for r in rows), len(rows)),
                fallback_path_rate=rate(sum("fallback" in p for p in paths), len(rows)),
                retry_rate=rate(sum("retry" in p for p in paths), len(rows)),
                answered_latency=latency([r.total_ms for r in rows if r.outcome == "answered"]),
            )
        workflows[name] = result
    usage = db.exec(window(select(LLMUsage), LLMUsage)).all()
    totals = list(summarize(usage)["model"].values())
    priced = [r for r in usage if r.cost_micro_usd is not None]
    return {
        "window_start_utc": start.isoformat(),
        "window_end_utc_exclusive": end.isoformat(),
        "incomplete_traces_excluded": len(requests) - len(done),
        "workflows": workflows,
        "recorded_model_calls": len(usage),
        "input_tokens": sum(t["input"] for t in totals),
        "output_tokens": sum(t["output"] for t in totals),
        "priced_estimate_usd": sum(r.cost_micro_usd for r in priced) / 1_000_000
        if priced
        else None,
        "unpriced_calls": len(usage) - len(priced),
        "estimate_complete_for_recorded_calls": bool(usage) and len(priced) == len(usage),
    }


def fraction(value: dict) -> str:
    checked = rate(value["passed"], value["total"])
    if checked["percent"] is None:
        return "Not measured (0 observations)"
    return f"{checked['passed']}/{checked['total']} ({checked['percent']:g}%)"


def render(report: dict) -> str:
    core, candidate, feedback = (
        report[k] for k in ("core_study", "candidate_comparison", "participant_study")
    )
    lines = [
        "# My local metrics report",
        "",
        "I use the recorded studies below separately. I have not rerun the models or treated "
        "old participant sessions as post-fix results.",
        "",
        f"Main reference: `{report['main_reference']}`. "
        "Each section states its own sample and scope.",
        "",
        "## Existing core evaluation",
        "",
        core["comparison_period"],
        "",
        "| Measure | Recorded result |",
        "|---|---|",
    ]
    for label, key in (
        ("Action-category matches", "action_matches"),
        ("Required keyword groups (not claim support)", "required_fact_groups"),
        ("Exact fixed emergency replies", "fixed_emergency_replies"),
        ("Claims marked supported by the model judge", "judge_supported_claims"),
    ):
        lines.append(f"| {label} | {fraction(core[key])} |")
    lines += [
        f"| Verified original-excerpt replies | {core['verified_excerpt_replies']} |",
        f"| Answers in the small model-judge sample | {core['judge_samples']} |",
        "",
        "The judge sample does not establish every answer's correctness. An action match "
        "or keyword match is not clinical accuracy.",
        "",
        "## Focused checks recorded with latest main",
        "",
        report["latest_main_focused_checks"]["scope"],
        "",
        "## Semantic-reading candidate comparison",
        "",
        f"Source: [PR #{candidate['pr']}]({candidate['source_url']}), "
        f"candidate snapshot `{candidate['commit']}`, compared with "
        f"`{candidate['before_commit']}`. {candidate['scope']}",
        "",
        "| Measure | Before | Candidate after |",
        "|---|---|---|",
    ]
    for key in candidate["before"]:
        lines.append(
            f"| {key.replace('_', ' ')} | {fraction(candidate['before'][key])} "
            f"| {fraction(candidate['after'][key])} |"
        )
    lines += [
        "",
        "Reading checks use different sample sets, so I do not calculate a before/after gain:",
    ]
    for row in candidate["reading"]:
        lines.append(f"- {row['name']}: {fraction(row)}")
    multi = candidate["multi_part"]
    lines += [
        "",
        f"Six multi-part cases (one run per setting): action matches "
        f"{fraction(multi['before_action_matches'])} before and "
        f"{fraction(multi['after_action_matches'])} after. Required keyword groups: "
        f"{fraction(multi['before_required_facts'])} before and "
        f"{fraction(multi['after_required_facts'])} after. "
        "The author's ADR explains the missing groups as harness effects; "
        "I retain the recorded counts rather than turning them into passes.",
    ]
    lines += [
        "",
        "## Recorded local load test",
        "",
        report["scripted_load_study"]["scope"],
        "",
        "| Model delay per call | Simultaneous | Answered / sent | Busy / sent | "
        "Recorded p50 / p95 ms | Responses/s |",
        "|---|---|---|---|---|---|",
    ]
    for row in report["scripted_load_study"]["rows"]:
        lines.append(
            f"| {row['delay_seconds']} s | {row['simultaneous']} "
            f"| {row['answered']}/{row['sent']} | {row['busy']}/{row['sent']} "
            f"| {row['p50_ms']} / {row['p95_ms']} | {row['responses_per_second']} |"
        )
    lines += [
        "",
        "These are scripted-model measurements, not hosted-model timings. At 16 simultaneous "
        "requests the recorded latency mixes answers with fast busy refusals, and responses/s "
        "includes refusals. I do not combine these rows into one percentile.",
        "",
        "## Existing participant feedback and task observations",
        "",
        feedback["comparison_period"],
        "",
        f"Feedback records: **{feedback['feedback_records']}**. Fuller task records: "
        f"**{feedback['task_record_sessions']} sessions**. Numeric ease-of-use ratings: "
        f"**{feedback['numeric_ratings']}**, mean **{feedback['mean_ease_of_use_out_of_5']}/5**. "
        f"{feedback['missing_numeric_ratings']} records have no numeric rating.",
        "",
        "| Recorded subtask | Completed / observed |",
        "|---|---|",
    ]
    for key, value in feedback["task_completion"].items():
        lines.append(f"| {key.replace('_', ' ')} | {fraction(value)} |")
    lines += [
        "",
        "These subtask rates are not an overall five-use-case success score. Feedback fixes "
        "have since been implemented; the original session outcomes are not a retest.",
        "",
    ]
    lines += [f"- {note}" for note in feedback["observations"]]
    lines += [
        "",
        "## Usage and optional database snapshot",
        "",
        f"The {feedback['sessions_with_model_call_counts']} recorded sessions list "
        f"{feedback['recorded_session_model_calls']} model calls in total. These include upload "
        "and reporting as well as Ask. They are not total project usage, and their token "
        "totals are not recorded in the session document.",
    ]
    runtime = report["database_snapshot"]
    if runtime is None:
        lines += [
            "",
            "Current database latency, retries, tokens and charges: **not measured in this "
            "report run**. Add `--database` to read an existing database without starting the app.",
        ]
    else:
        lines += [
            "",
            f"Database window: {runtime['window_start_utc']} to "
            f"{runtime['window_end_utc_exclusive']} (end exclusive).",
            "",
            "Answered outcomes are operational counts, not reviewed accuracy or task success.",
        ]
        if not runtime["workflows"]:
            lines.append("No completed request traces in the selected window: not measured.")
        for name, workflow in runtime["workflows"].items():
            lines.append(
                f"- {name}: {workflow['completed_requests']} completed requests; "
                f"nonbusy latency {workflow['nonbusy_latency']}"
            )
            for key, value in workflow.items():
                if key.endswith("_rate"):
                    lines.append(f"  - {key}: {fraction(value)}")
        lines += [
            f"- Recorded calls: {runtime['recorded_model_calls']}; input/output tokens: "
            f"{runtime['input_tokens']}/{runtime['output_tokens']}.",
            f"- Priced estimate (USD): {runtime['priced_estimate_usd']}; unpriced calls: "
            f"{runtime['unpriced_calls']}. Complete for recorded calls: "
            f"{runtime['estimate_complete_for_recorded_calls']}.",
        ]
    lines += [
        "",
        "## Sources and repeatability",
        "",
        "I keep the report definitions in [metrics-definitions.md](metrics-definitions.md). "
        "The local evidence fingerprints are checked before calculation. The candidate "
        "numbers are attributed to their author's recorded summary, not newly executed tests.",
        "",
    ]
    lines += [f"- `{s['path']}`" for s in report["sources"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--hours", type=float, default=24)
    parser.add_argument("--until", type=datetime.fromisoformat)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not 0 < args.hours <= 24 * 365:
        parser.error("hours must be positive and at most one year")
    if not args.database and (args.until is not None or args.hours != 24):
        parser.error("A runtime window requires --database")
    try:
        report = recorded_report()
        if args.database:
            end = args.until or datetime.now(UTC)
            with readonly_database(args.database) as db:
                report["database_snapshot"] = runtime_report(
                    db, end - timedelta(hours=args.hours), end
                )
    except (ValueError, KeyError, OSError, SQLAlchemyError):
        parser.error(
            "Cannot validate evidence or read the existing metrics database/window; "
            "check the source files and use an explicit time zone. No data was changed."
        )
    sys.stdout.write(json.dumps(report, indent=2) + "\n" if args.json else render(report))


if __name__ == "__main__":
    main()
