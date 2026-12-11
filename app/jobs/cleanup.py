"""Deleting a patient's data, on request and after the retention time (ADR-0031 rule 4, ADR-0062).

`delete_patient_data` removes one patient everywhere: every table row that carries their ID, the
`Patient` row, their PDFs and search index, and any short-term conversation held in memory. The
sign-in identity (`User`) stays, and the owner gets a fresh blank patient so they can upload
again. `expire_old_patients` applies the 30-day rule through that same function, and also purges
finished aide invitations, which are the only place an aide's email address is kept.

Nothing here logs or returns patient text: only IDs and counts.
"""

import json
import logging
import sys
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta

from pydantic import BaseModel
from sqlalchemy import or_
from sqlmodel import Session, SQLModel, delete, select

from app.config import Settings, get_settings
from app.db import get_engine, init_db
from app.memory.session import SessionMemory, get_session_memory
from app.models import (
    AccessEvent,
    AccessEventKind,
    AideAlertSetting,
    AlertEvent,
    Chunk,
    Document,
    DocumentPage,
    Invite,
    InviteStatus,
    Job,
    LLMUsage,
    MedicinePlan,
    MemoryConfirmation,
    Patient,
    PatientAccess,
    PatientMemoryEntry,
    PossibleMissedLine,
    ProfileChange,
    ProfileItem,
    ProfileStatus,
    ProfileVersion,
    QALog,
    RequestTrace,
    RetrievalState,
    Role,
    TraceStep,
    VisitPlan,
)
from app.storage import delete_patient_files

logger = logging.getLogger(__name__)

# Every table with a `patient_id` column, children before the rows they point at, so the foreign
# keys (enforced by SQLite) are never broken half-way. tests/jobs/test_cleanup.py fails if a new
# table with a `patient_id` is added to the models and not listed here.
PATIENT_TABLES: tuple[type[SQLModel], ...] = (
    MemoryConfirmation,  # used preview IDs; never health text
    PatientMemoryEntry,  # -> profileversion; contains confirmed patient reports
    MedicinePlan,  # -> profileitem
    VisitPlan,  # -> profileitem
    ProfileChange,  # -> profileversion
    PossibleMissedLine,  # -> profileversion
    RetrievalState,  # -> profileversion
    Chunk,  # -> profileversion
    ProfileItem,  # -> profileversion
    Job,  # -> document
    ProfileVersion,  # -> document
    DocumentPage,  # -> document
    Document,
    AideAlertSetting,
    AlertEvent,
    Invite,  # holds the aide's email address
    PatientAccess,
    AccessEvent,
    LLMUsage,  # counts only, no text; deleted too (ADR-0062)
    QALog,  # IDs and timings only; deleted too (ADR-0062)
    TraceStep,  # step names and times only; deleted too (ADR-0064)
    RequestTrace,  # one row per request, no text (ADR-0064)
)


class DeletionResult(BaseModel):
    """What one deletion did. Counts and flags only: never an ID of a row, never text."""

    patient_found: bool
    rows_deleted: dict[str, int]
    conversations_forgotten: int
    # False when the folder could not be removed. The rows are already gone, so this is the one
    # outcome a person has to act on: the papers are still on disk (ADR-0062).
    files_removed: bool
    file_error: str | None = None  # the type of the error, such as "PermissionError"
    blank_patient_created: bool = False


class ExpiryResult(BaseModel):
    patients_deleted: int
    skipped_no_discharge_date: int
    skipped_recent_upload: int
    file_failures: int
    invites_purged: int
    traces_purged: int = 0


def _blank_patient_for(db: Session, owner_user_id: str) -> None:
    """Give the owner a new empty patient, so their account can upload again.

    A patient is created only when someone first signs in (app/auth/routes.py), so without this
    the owner would be left with no patient to upload into.
    """
    patient = Patient(owner_user_id=owner_user_id)
    db.add(patient)
    db.flush()
    db.add(PatientAccess(patient_id=patient.id, user_id=owner_user_id, role=Role.OWNER))
    db.add(
        AccessEvent(
            kind=AccessEventKind.PATIENT_CREATED, patient_id=patient.id, user_id=owner_user_id
        )
    )


def delete_patient_data(
    db: Session,
    settings: Settings,
    patient_id: str,
    *,
    memory: SessionMemory | None = None,
    blank_patient: bool = True,
) -> DeletionResult:
    """Delete everything held for one patient. Safe to run twice.

    The database work is one transaction; the files are removed only after it committed, so a
    failure can never leave a row pointing at a missing file. If the files cannot be removed the
    result says so (`files_removed=False`) and an error is logged with the patient's ID.
    """
    patient = db.get(Patient, patient_id)
    owner_user_id = patient.owner_user_id if patient is not None else None

    rows_deleted: dict[str, int] = {}
    try:
        for model in PATIENT_TABLES:
            result = db.exec(delete(model).where(model.patient_id == patient_id))
            rows_deleted[model.__tablename__] = result.rowcount
        # The row count, not "the patient was there a moment ago": when two deletions of the same
        # patient race (two requests, or two workers' cleanup runs), only the one that really
        # removed the row gives the owner a blank patient, so they do not end up with two.
        removed = db.exec(delete(Patient).where(Patient.id == patient_id)).rowcount
        rows_deleted[Patient.__tablename__] = removed
        patient_removed_here = removed == 1 and owner_user_id is not None
        if patient_removed_here and blank_patient:
            _blank_patient_for(db, owner_user_id)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    db.expire_all()

    memory = memory if memory is not None else get_session_memory()
    forgotten = memory.forget_patient(patient_id)

    files_removed, file_error = True, None
    try:
        delete_patient_files(settings.storage_dir, patient_id)
    except OSError as error:
        files_removed, file_error = False, type(error).__name__
        logger.error(
            "PATIENT FILES NOT DELETED: patient=%s error=%s. The database rows are gone but "
            "storage/patients/%s is still on disk and must be removed by hand.",
            patient_id,
            file_error,
            patient_id,
        )

    result = DeletionResult(
        patient_found=patient is not None,
        rows_deleted=rows_deleted,
        conversations_forgotten=forgotten,
        files_removed=files_removed,
        file_error=file_error,
        blank_patient_created=patient_removed_here and blank_patient,
    )
    logger.info(
        "Patient data deleted: patient=%s found=%s rows=%d conversations=%d files_removed=%s",
        patient_id,
        result.patient_found,
        sum(rows_deleted.values()),
        forgotten,
        files_removed,
    )
    return result


def discharge_date_of(db: Session, patient: Patient) -> date | None:
    """The date the 30 days count from, or None when the patient has none (ADR-0062).

    `Patient.discharge_date` wins when something has set it. Otherwise it is the discharge date
    in the newest CONFIRMED profile version, which is where the app really keeps it: the
    extraction writes it there, and the patient confirmed it. A draft is not used, because the
    patient has not agreed it is right. A missing or unreadable date is None, never a guess.
    """
    if patient.discharge_date is not None:
        return patient.discharge_date
    version = db.exec(
        select(ProfileVersion)
        .where(
            ProfileVersion.patient_id == patient.id,
            ProfileVersion.status == ProfileStatus.CONFIRMED,
        )
        .order_by(ProfileVersion.version.desc())
    ).first()
    if version is None or not version.discharge_date:
        return None
    try:
        return date.fromisoformat(version.discharge_date)
    except ValueError:
        return None


def purge_old_invites(db: Session, settings: Settings, today: date) -> int:
    """Delete finished invitations older than `invite_retention_days`; returns how many.

    An invitation holds the aide's email address, and nothing used to delete it (FIND-001).
    Pending invitations that can still be accepted are always kept. A finished one is an
    accepted or cancelled one (old when created before the cutoff) or one that was never accepted
    and ran out (old when it expired before the cutoff).
    """
    cutoff = datetime.combine(today, time.min, tzinfo=UTC) - timedelta(
        days=settings.invite_retention_days
    )
    finished = Invite.status != InviteStatus.PENDING
    result = db.exec(
        delete(Invite).where(
            or_(
                (finished) & (Invite.created_at < cutoff),
                (Invite.status == InviteStatus.PENDING) & (Invite.expires_at < cutoff),
            )
        )
    )
    db.commit()
    return result.rowcount


def newest_upload_date(db: Session, patient_id: str) -> date | None:
    """The day the patient's newest document was uploaded, or None if there is none."""
    uploaded = db.exec(
        select(Document.uploaded_at)
        .where(Document.patient_id == patient_id)
        .order_by(Document.uploaded_at.desc())
    ).first()
    return uploaded.date() if uploaded is not None else None


def purge_old_traces(db: Session, settings: Settings, today: date) -> int:
    """Delete trace rows tied to no patient once older than `trace_retention_days`, and at once
    any rows still naming a patient who is gone; returns how many requests went. A patient's own
    rows go with the patient (ADR-0064), but a trace written while the deletion was committing
    can keep the deleted ID, so those are caught here."""
    cutoff = datetime.combine(today, time.min, tzinfo=UTC) - timedelta(
        days=settings.trace_retention_days
    )
    patients = select(Patient.id)
    db.exec(
        delete(TraceStep).where(
            or_(
                (TraceStep.patient_id.is_(None)) & (TraceStep.created_at < cutoff),
                TraceStep.patient_id.is_not(None) & TraceStep.patient_id.not_in(patients),
            )
        )
    )
    result = db.exec(
        delete(RequestTrace).where(
            or_(
                (RequestTrace.patient_id.is_(None)) & (RequestTrace.created_at < cutoff),
                RequestTrace.patient_id.is_not(None) & RequestTrace.patient_id.not_in(patients),
            )
        )
    )
    db.commit()
    return result.rowcount


def expire_old_patients(
    db: Session,
    settings: Settings,
    today: date,
    *,
    memory: SessionMemory | None = None,
) -> ExpiryResult:
    """Delete patients whose retention time is over, and purge old finished invitations.

    A patient is deleted only when BOTH hold, with N = `patient_retention_days`:
    1. discharge date D + N days is before today (the last day kept is D + N; day 31 is deleted);
    2. the newest document was uploaded on a day U with U + N days before today, so a discharge
       date the patient confirmed by mistake cannot delete papers they only just uploaded.
    A patient with no discharge date is never deleted by this rule, because inventing a date could
    delete papers that are still in use, and one with no document (or no upload time) is kept too.
    """
    deleted = skipped = skipped_recent = file_failures = 0
    for patient in db.exec(select(Patient)).all():
        discharged = discharge_date_of(db, patient)
        if discharged is None:
            skipped += 1
            continue
        try:
            last_day_kept = discharged + timedelta(days=settings.patient_retention_days)
        except OverflowError:  # a date so far out that the model must have misread it
            skipped += 1
            continue
        if last_day_kept >= today:
            continue
        uploaded = newest_upload_date(db, patient.id)
        if uploaded is None or uploaded + timedelta(days=settings.patient_retention_days) >= today:
            skipped_recent += 1
            continue
        result = delete_patient_data(db, settings, patient.id, memory=memory)
        deleted += 1
        file_failures += 0 if result.files_removed else 1
    return ExpiryResult(
        patients_deleted=deleted,
        skipped_no_discharge_date=skipped,
        skipped_recent_upload=skipped_recent,
        file_failures=file_failures,
        invites_purged=purge_old_invites(db, settings, today),
        traces_purged=purge_old_traces(db, settings, today),
    )


class PeriodicCleanup:
    """Runs the cleanup every so often on one background thread. No new dependency (ADR-0062)."""

    def __init__(self, run_once: Callable[[], object], interval_seconds: float) -> None:
        self._run_once = run_once
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="cleanup", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._thread.join(timeout)

    def _loop(self) -> None:
        # Run once right away, so a server that restarts often still cleans up, then wait.
        while True:
            try:
                self._run_once()
            except Exception as error:  # one bad run must not end the schedule
                logger.error("Cleanup run failed (%s)", type(error).__name__)
            if self._stop.wait(self._interval):
                return


def run_cleanup(settings: Settings | None = None) -> ExpiryResult:
    """One cleanup run with its own database session, for the command and the periodic thread."""
    settings = settings or get_settings()
    with Session(get_engine()) as db:
        result = expire_old_patients(db, settings, date.today())
    logger.info(
        "Cleanup run: patients_deleted=%d skipped_no_discharge_date=%d skipped_recent_upload=%d "
        "file_failures=%d "
        "invites_purged=%d traces_purged=%d",
        result.patients_deleted,
        result.skipped_no_discharge_date,
        result.skipped_recent_upload,
        result.file_failures,
        result.invites_purged,
        result.traces_purged,
    )
    return result


def main() -> int:
    """`python -m app.jobs.cleanup`: run once and print the counts. Nonzero if files remain."""
    logging.basicConfig(level=logging.INFO)
    init_db(get_engine())
    result = run_cleanup()
    sys.stdout.write(json.dumps(result.model_dump(), indent=2) + "\n")
    return 1 if result.file_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
