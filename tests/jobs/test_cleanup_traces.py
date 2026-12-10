"""Trace rows that belong to no patient are kept for a limited time only (ADR-0064)."""

from datetime import UTC, date, datetime, timedelta

from sqlmodel import Session, select

from app.jobs.cleanup import expire_old_patients
from app.models import RequestTrace, TraceStep
from tests.auth.helpers import make_settings
from tests.jobs.helpers import make_owner

TODAY = date(2026, 12, 9)


def at(days_ago: int) -> datetime:
    return datetime.combine(TODAY, datetime.min.time(), tzinfo=UTC) - timedelta(days=days_ago)


def test_old_patientless_traces_are_purged_and_new_ones_kept(db: Session, tmp_path):
    for request_id, days_ago in (("a" * 32, 31), ("b" * 32, 1)):
        db.add(
            RequestTrace(
                id=request_id, created_at=at(days_ago), workflow="other", route="r", method="GET"
            )
        )
        db.add(
            TraceStep(
                request_id=request_id,
                created_at=at(days_ago),
                seq=1,
                step="x",
                status="ok",
                attempt=1,
                ms=0,
            )
        )
    db.commit()

    result = expire_old_patients(db, make_settings(storage_dir=tmp_path), TODAY)

    assert result.traces_purged == 1
    db.expire_all()
    assert [row.id for row in db.exec(select(RequestTrace)).all()] == ["b" * 32]
    assert [row.request_id for row in db.exec(select(TraceStep)).all()] == ["b" * 32]


def test_traces_still_naming_a_deleted_patient_are_purged_at_once(db: Session, tmp_path):
    # A trace written while the patient's deletion was committing keeps the deleted ID.
    _, living = make_owner(db, "Alex")
    kept_id = living.id
    for request_id, patient_id in (("c" * 32, "gone-patient"), ("d" * 32, kept_id)):
        db.add(
            RequestTrace(
                id=request_id,
                created_at=at(0),
                workflow="ask",
                route="r",
                method="POST",
                patient_id=patient_id,
            )
        )
        db.add(
            TraceStep(
                request_id=request_id,
                patient_id=patient_id,
                created_at=at(0),
                seq=1,
                step="x",
                status="ok",
                attempt=1,
                ms=0,
            )
        )
    db.commit()

    result = expire_old_patients(db, make_settings(storage_dir=tmp_path), TODAY)

    assert result.traces_purged == 1
    db.expire_all()
    assert [row.id for row in db.exec(select(RequestTrace)).all()] == ["d" * 32]
    assert [row.request_id for row in db.exec(select(TraceStep)).all()] == ["d" * 32]
