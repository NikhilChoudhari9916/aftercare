"""The trace report: latency, errors and rates per workflow, with no IDs or text (ADR-0064)."""

from datetime import UTC, datetime, timedelta

from sqlmodel import Session

from app.models import RequestTrace, TraceStep
from app.trace_report import build_report, nearest_rank, render


def add_request(
    db: Session,
    request_id: str,
    *,
    workflow: str = "ask",
    total_ms: int = 100,
    outcome: str | None = "answered",
    error_category: str | None = None,
    steps: tuple[tuple[str, str, int], ...] = (),
    patient_id: str | None = None,
    created_at: datetime | None = None,
) -> None:
    db.add(
        RequestTrace(
            id=request_id,
            workflow=workflow,
            route="/r",
            method="POST",
            http_status=503 if error_category == "busy" else 200,
            outcome=outcome,
            error_category=error_category,
            total_ms=total_ms,
            patient_id=patient_id,
            created_at=created_at or datetime.now(UTC),
        )
    )
    for seq, (step, status, ms) in enumerate(steps, start=1):
        db.add(
            TraceStep(
                request_id=request_id,
                seq=seq,
                step=step,
                status=status,
                attempt=1,
                ms=ms,
                input_tokens=100 if step.startswith("model:") else None,
                output_tokens=20 if step.startswith("model:") else None,
                error_category="tool_error" if status == "error" else None,
            )
        )
    db.commit()


def test_percentiles_use_nearest_rank():
    values = list(range(1, 101))
    assert nearest_rank(values, 50) == 50
    assert nearest_rank(values, 95) == 95
    assert nearest_rank([7], 95) == 7


def test_rates_are_per_ask_request(db: Session):
    add_request(db, "a" * 32, steps=(("router", "ok", 5), ("model:agent", "ok", 40)))
    add_request(db, "b" * 32, steps=(("retry", "retry", 1), ("agent", "ok", 3)))
    add_request(db, "c" * 32, outcome="fallback", steps=(("fallback", "fallback", 1),))
    add_request(db, "d" * 32, outcome=None, error_category="busy")
    add_request(db, "e" * 32, workflow="summary", outcome=None, total_ms=10)

    report = build_report(db)

    ask = report.workflows["ask"]
    assert ask.requests == 4
    assert (ask.retry_rate, ask.fallback_rate, ask.busy_rate) == (0.25, 0.25, 0.25)
    assert ask.errors_by_category == {"busy": 1}
    assert ask.avg_input_tokens == 25.0 and ask.avg_output_tokens == 5.0
    assert report.workflows["summary"].requests == 1
    assert report.workflows["summary"].retry_rate is None  # Ask-only figures
    assert report.steps["model:agent"].count == 1


def test_a_retry_inside_a_split_part_counts_as_a_retry(db: Session):
    add_request(db, "a" * 32, steps=(("part1:retry", "retry", 1),))
    add_request(db, "b" * 32)

    assert build_report(db).workflows["ask"].retry_rate == 0.5


def test_busy_refusals_do_not_pull_asks_latency_down(db: Session):
    add_request(db, "a" * 32, total_ms=4000)
    add_request(db, "b" * 32, total_ms=6000)
    for index in range(3):
        add_request(db, str(index) * 32, outcome=None, error_category="busy", total_ms=2)

    ask = build_report(db).workflows["ask"]

    assert ask.requests == 5 and ask.busy_rate == 0.6
    assert (ask.p50_ms, ask.p95_ms) == (4000, 6000)


def test_the_since_window_leaves_out_older_requests(db: Session):
    add_request(db, "a" * 32, created_at=datetime.now(UTC) - timedelta(hours=5))
    add_request(db, "b" * 32)

    report = build_report(db, since=datetime.now(UTC) - timedelta(hours=1))

    assert report.workflows["ask"].requests == 1


def test_an_empty_database_gives_an_empty_report(db: Session):
    report = build_report(db)

    assert report.workflows == {} and report.steps == {}
    assert "No requests" in render(report)


def test_the_report_prints_no_ids(db: Session):
    add_request(db, "f" * 32, patient_id=None, steps=(("tool:x", "error", 2),))

    text = render(build_report(db))

    assert "f" * 32 not in text
    assert "ask" in text and "tool:x" in text
