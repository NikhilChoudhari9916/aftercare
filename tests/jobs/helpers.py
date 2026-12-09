"""Builds a patient with a row in every table that holds patient data, plus files and memory."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlmodel import Session, select

from app.auth.routes import find_or_create_user
from app.jobs.cleanup import PATIENT_TABLES
from app.memory.session import SessionMemory
from app.models import (
    AccessEvent,
    AccessEventKind,
    AccessStatus,
    AideAlertSetting,
    AlertEvent,
    Chunk,
    ChunkSource,
    Document,
    DocumentPage,
    Invite,
    InviteStatus,
    Job,
    JobStatus,
    JobType,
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
    User,
    VisitPlan,
    VisitStatus,
    utc_now,
)
from app.storage import save_index_file, save_pdf

# Text that stands in for patient data. A test fails if it ever shows up in a log or a response.
# Uploaded long before any test "today", so the expiry guard on recent uploads does not apply.
OLD_UPLOAD = datetime(2025, 6, 1, 12, 0, tzinfo=UTC)
SECRET_TEXT = "ZEBRA-WARFARIN-5MG-secret"
AIDE_EMAIL = "private.aide@example.com"


@dataclass
class Populated:
    patient_id: str
    owner_id: str
    aide_id: str
    document_id: str
    session_key: str


def make_owner(db: Session, name: str, email: str | None = None) -> tuple[User, Patient]:
    user = find_or_create_user(
        db, sub=f"sub-{name}", email=email or f"{name}@example.com", display_name=name.title()
    )
    patient = db.exec(select(Patient).where(Patient.owner_user_id == user.id)).first()
    return user, patient


def populate(
    db: Session,
    storage_dir: Path,
    memory: SessionMemory,
    name: str,
    *,
    discharge: str | None = "2026-01-01",
    uploaded: datetime = OLD_UPLOAD,
) -> Populated:
    """One new patient with an aide and at least one row in every table that holds patient data."""
    owner, patient = make_owner(db, name)
    return fill(db, storage_dir, memory, owner, patient, name, discharge, uploaded)


def populate_existing(
    db: Session,
    storage_dir: Path,
    memory: SessionMemory,
    patient_id: str,
    name: str = "signed-in",
    *,
    discharge: str | None = "2026-01-01",
    uploaded: datetime = OLD_UPLOAD,
) -> Populated:
    """The same, for a patient who already exists (one made by signing in through the app)."""
    patient = db.get(Patient, patient_id)
    return fill(
        db,
        storage_dir,
        memory,
        db.get(User, patient.owner_user_id),
        patient,
        name,
        discharge,
        uploaded,
    )


def fill(
    db: Session,
    storage_dir: Path,
    memory: SessionMemory,
    owner: User,
    patient: Patient,
    name: str,
    discharge: str | None,
    uploaded: datetime = OLD_UPLOAD,
) -> Populated:
    aide, _aide_own_patient = make_owner(db, f"{name}-aide", AIDE_EMAIL)
    pid = patient.id

    db.add(
        PatientAccess(patient_id=pid, user_id=aide.id, role=Role.AIDE, status=AccessStatus.ACTIVE)
    )
    db.add(AideAlertSetting(patient_id=pid, user_id=aide.id, tier1=True, tier2=True))
    db.add(AlertEvent(patient_id=pid, aide_user_id=aide.id, tier=1, sent=True))
    db.add(
        Invite(
            patient_id=pid,
            email=AIDE_EMAIL,
            invited_by_user_id=owner.id,
            status=InviteStatus.ACCEPTED,
            expires_at=utc_now() + timedelta(days=7),
        )
    )
    db.add(AccessEvent(kind=AccessEventKind.DENIED, patient_id=pid, user_id=aide.id))

    document = Document(patient_id=pid, page_count=1, uploaded_at=uploaded)
    db.add(document)
    db.flush()
    db.add(DocumentPage(document_id=document.id, patient_id=pid, number=1, text=SECRET_TEXT))
    db.add(
        Job(
            patient_id=pid,
            document_id=document.id,
            type=JobType.EXTRACT,
            status=JobStatus.SUCCEEDED,
        )
    )
    version = ProfileVersion(
        patient_id=pid,
        document_id=document.id,
        version=1,
        status=ProfileStatus.CONFIRMED,
        discharge_date=discharge,
        confirmed_at=utc_now(),
    )
    db.add(version)
    db.flush()
    item = ProfileItem(
        profile_version_id=version.id,
        patient_id=pid,
        section="medicines",
        position=0,
        data=f'{{"name": "{SECRET_TEXT}"}}',
        quote_status="verified",
        confirmed=True,
    )
    db.add(item)
    db.flush()
    db.add(MedicinePlan(patient_id=pid, profile_item_id=item.id, times='["08:00"]'))
    db.add(VisitPlan(patient_id=pid, profile_item_id=item.id, status=VisitStatus.NOT_BOOKED))
    db.add(
        PossibleMissedLine(
            patient_id=pid, profile_version_id=version.id, page=1, excerpt=SECRET_TEXT
        )
    )
    db.add(
        ProfileChange(
            patient_id=pid,
            profile_version_id=version.id,
            item_id=item.id,
            section="medicines",
            before_data=f'{{"name": "{SECRET_TEXT}"}}',
        )
    )
    db.add(RetrievalState(profile_version_id=version.id, patient_id=pid, ready=True))
    db.add(
        Chunk(
            patient_id=pid,
            profile_version_id=version.id,
            source=ChunkSource.DOCUMENT,
            ref="D1",
            position=1,
            page=1,
            section="medicines",
            text=SECRET_TEXT,
        )
    )
    db.add(
        LLMUsage(
            patient_id=pid,
            user_id=owner.id,
            purpose="agent",
            model="m",
            input_tokens=1,
            output_tokens=1,
        )
    )
    db.add(
        MemoryConfirmation(
            id=f"receipt-{name}", patient_id=pid, expires_at=int(utc_now().timestamp()) + 600
        )
    )
    db.add(
        PatientMemoryEntry(
            patient_id=pid,
            user_id=owner.id,
            profile_version_id=version.id,
            kind="SYMPTOM",
            occurred_at=utc_now(),
            text=SECRET_TEXT,
            safety_tier=3,
            confirmation_id=f"preview-{name}",
        )
    )
    db.add(
        QALog(
            patient_id=pid,
            user_id=owner.id,
            tier=3,
            decided_by="rules",
            task="MEDICINE",
            outcome="answered",
        )
    )
    db.add(
        RequestTrace(
            id=f"req-{name}-0001",
            workflow="ask",
            route="/patients/{patient_id}/ask",
            method="POST",
            patient_id=pid,
            user_id=owner.id,
        )
    )
    db.add(
        TraceStep(
            request_id=f"req-{name}-0001", patient_id=pid, seq=1, step="router", status="ok", ms=1
        )
    )
    db.commit()

    save_pdf(storage_dir, pid, document.id, b"%PDF-1.7 " + SECRET_TEXT.encode())
    save_index_file(storage_dir, pid, "index.faiss", SECRET_TEXT.encode())
    session_key = f"session-{name}"
    memory.remember(session_key, pid, SECRET_TEXT, SECRET_TEXT, SECRET_TEXT)
    memory.remember(f"aide-{session_key}", pid, SECRET_TEXT, SECRET_TEXT, None)
    return Populated(pid, owner.id, aide.id, document.id, session_key)


def rows_of(db: Session, patient_id: str) -> dict[str, list[str]]:
    """Every row that belongs to one patient, as sorted primary keys per table."""
    found: dict[str, list[str]] = {}
    for model in PATIENT_TABLES:
        pk = next(iter(model.__table__.primary_key.columns)).name
        rows = db.exec(select(model).where(model.patient_id == patient_id)).all()
        found[model.__tablename__] = sorted(str(getattr(row, pk)) for row in rows)
    found["patient"] = [row.id for row in db.exec(select(Patient).where(Patient.id == patient_id))]
    return found
