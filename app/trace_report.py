"""Prints how requests went, from the trace tables (ADR-0064).

    python -m app.trace_report [--since-hours N]

Per workflow: request count, latency (p50, p95, max; for Ask, busy refusals are left out of the
times), errors by category, and for Ask the share of questions that needed a retry, ended in the
safe fallback or were refused as busy, plus average tokens. Per step: count, latency and error
rate. Read-only, and it prints no request, patient or user IDs: only workflow and step names,
counts and times.
"""

import argparse
import math
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlmodel import Session, select

from app.db import get_engine
from app.models import RequestTrace, TraceStep


class WorkflowStats(BaseModel):
    requests: int
    p50_ms: int
    p95_ms: int
    max_ms: int
    errors_by_category: dict[str, int]
    # Ask only; None for other workflows.
    outcomes: dict[str, int] | None = None
    retry_rate: float | None = None
    fallback_rate: float | None = None
    busy_rate: float | None = None
    avg_input_tokens: float | None = None
    avg_output_tokens: float | None = None


class StepStats(BaseModel):
    count: int
    p50_ms: int
    p95_ms: int
    error_rate: float


class TraceReport(BaseModel):
    workflows: dict[str, WorkflowStats]
    steps: dict[str, StepStats]


def nearest_rank(values: list[int], percentile: int) -> int:
    """The nearest-rank percentile: the smallest value with at least that share at or below it."""
    ordered = sorted(values)
    return ordered[max(1, math.ceil(percentile / 100 * len(ordered))) - 1]


def _rate(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def _is_retry(step: str) -> bool:
    """A retry step, including one inside a split question's part ("part1:retry")."""
    return step == "retry" or step.endswith(":retry")


def _ask_figures(requests: list[RequestTrace], steps_by_request: dict) -> dict:
    count = len(requests)
    retried = sum(
        1 for r in requests if any(_is_retry(s.step) for s in steps_by_request.get(r.id, []))
    )
    tokens_in = sum(s.input_tokens or 0 for r in requests for s in steps_by_request.get(r.id, []))
    tokens_out = sum(s.output_tokens or 0 for r in requests for s in steps_by_request.get(r.id, []))
    return {
        "outcomes": dict(Counter(r.outcome or "none" for r in requests)),
        "retry_rate": _rate(retried, count),
        "fallback_rate": _rate(sum(r.outcome == "fallback" for r in requests), count),
        "busy_rate": _rate(sum(r.error_category == "busy" for r in requests), count),
        "avg_input_tokens": round(tokens_in / count, 1),
        "avg_output_tokens": round(tokens_out / count, 1),
    }


def build_report(db: Session, *, since: datetime | None = None) -> TraceReport:
    query = select(RequestTrace)
    if since is not None:
        query = query.where(RequestTrace.created_at >= since)
    requests = db.exec(query).all()
    ids = {r.id for r in requests}
    steps = [s for s in db.exec(select(TraceStep)).all() if s.request_id in ids]
    steps_by_request: dict[str, list[TraceStep]] = defaultdict(list)
    for step in steps:
        steps_by_request[step.request_id].append(step)

    by_workflow: dict[str, list[RequestTrace]] = defaultdict(list)
    for request in requests:
        by_workflow[request.workflow].append(request)
    workflows = {}
    for name, group in sorted(by_workflow.items()):
        # A busy refusal returns at once, so counting it would make Ask look faster than it
        # is; it is still counted in requests and in the busy rate.
        answered = [r for r in group if r.error_category != "busy"] or group
        times = [r.total_ms or 0 for r in answered]
        workflows[name] = WorkflowStats(
            requests=len(group),
            p50_ms=nearest_rank(times, 50),
            p95_ms=nearest_rank(times, 95),
            max_ms=max(times),
            errors_by_category=dict(Counter(r.error_category for r in group if r.error_category)),
            **(_ask_figures(group, steps_by_request) if name == "ask" else {}),
        )

    by_step: dict[str, list[TraceStep]] = defaultdict(list)
    for step in steps:
        by_step[step.step].append(step)
    step_stats = {
        name: StepStats(
            count=len(group),
            p50_ms=nearest_rank([s.ms for s in group], 50),
            p95_ms=nearest_rank([s.ms for s in group], 95),
            error_rate=_rate(sum(s.status == "error" for s in group), len(group)),
        )
        for name, group in sorted(by_step.items())
    }
    return TraceReport(workflows=workflows, steps=step_stats)


def render(report: TraceReport) -> str:
    if not report.workflows:
        return "No requests recorded yet."
    lines = ["Workflows:"]
    for name, w in report.workflows.items():
        errors = ", ".join(f"{k} {v}" for k, v in sorted(w.errors_by_category.items())) or "none"
        lines.append(
            f"  {name:<14} {w.requests:>5} requests  p50 {w.p50_ms:>6} ms  "
            f"p95 {w.p95_ms:>6} ms  max {w.max_ms:>6} ms  errors: {errors}"
        )
        if w.outcomes is not None:
            outcomes = ", ".join(f"{k} {v}" for k, v in sorted(w.outcomes.items()))
            lines.append(
                f"  {'':<14} outcomes: {outcomes}; retry {w.retry_rate:.0%}, "
                f"fallback {w.fallback_rate:.0%}, busy {w.busy_rate:.0%}; "
                f"tokens per question {w.avg_input_tokens:.0f} in, {w.avg_output_tokens:.0f} out"
            )
    lines.append("Steps:")
    for name, s in report.steps.items():
        lines.append(
            f"  {name:<34} {s.count:>5}  p50 {s.p50_ms:>6} ms  p95 {s.p95_ms:>6} ms  "
            f"errors {s.error_rate:.0%}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Latency, errors and rates from request traces.")
    parser.add_argument("--since-hours", type=float, default=None)
    args = parser.parse_args(argv)
    since = (
        datetime.now(UTC) - timedelta(hours=args.since_hours)
        if args.since_hours is not None
        else None
    )
    with Session(get_engine()) as db:
        sys.stdout.write(render(build_report(db, since=since)) + "\n")


if __name__ == "__main__":
    main()
