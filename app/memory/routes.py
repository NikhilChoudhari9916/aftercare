"""Owner-only memory preview/confirm, corrections, deletion and deterministic visit prep."""

import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlmodel import delete, func, select, update

from app.auth.dependencies import AppSettings, CurrentUser, DbSession, require_access
from app.deadline import DeadlineLLM
from app.llm import LLM
from app.memory.confirmation import issue_preview, verify_preview
from app.memory.records import EntryIn, EntryKind, EntryOut, SaveEntryIn, entry_out, read_entries
from app.memory.visit_prep import VisitPrep, build_visit_prep
from app.models import (
    MemoryConfirmation,
    PatientAccess,
    PatientMemoryEntry,
    ProfileStatus,
    ProfileVersion,
    Role,
    utc_now,
)
from app.qa.routes import get_question_llm
from app.safety.context import safety_context
from app.safety.gate import run_gate
from app.safety.messages import care_team_line
from app.safety.rules import Tier
from app.summary.profile import ConfirmedProfile, load_confirmed_profile
from app.tracing import get_trace, traced_route
from app.tracing_llm import TracingLLM
from app.usage import MeteredLLM, UsageRecorder

router = APIRouter()
Owner = Annotated[PatientAccess, Depends(require_access(Role.OWNER))]
MemoryLLM = Annotated[LLM, Depends(get_question_llm)]


@router.get("/patients/{patient_id}/visit-prep", response_model=VisitPrep)
@traced_route("visit_prep")
def get_visit_prep(patient_id: str, _access: Owner, db: DbSession, response: Response) -> VisitPrep:
    response.headers["Cache-Control"] = "no-store"
    return build_visit_prep(db, patient_id, _profile(db, patient_id))


def _profile(db: DbSession, patient_id: str) -> ConfirmedProfile:
    latest = db.exec(
        select(ProfileVersion)
        .where(ProfileVersion.patient_id == patient_id)
        .order_by(ProfileVersion.version.desc())
    ).first()
    if latest is None or latest.status != ProfileStatus.CONFIRMED:
        raise HTTPException(404, "Please confirm your latest papers first.")
    profile = load_confirmed_profile(db, patient_id)
    if profile is None:
        raise HTTPException(404, "Please confirm your latest papers first.")
    return profile


def _row(db: DbSession, patient_id: str, entry_id: str) -> PatientMemoryEntry:
    row = db.exec(
        select(PatientMemoryEntry).where(
            PatientMemoryEntry.patient_id == patient_id,
            PatientMemoryEntry.id == entry_id,
        )
    ).first()
    if row is None:
        raise HTTPException(404, "Not found")
    return row


def _check_entry(
    db: DbSession,
    patient_id: str,
    body: EntryIn,
    profile: ConfirmedProfile,
) -> tuple[str | None, PatientMemoryEntry | None]:
    if body.profile_version_id != profile.version_id:
        raise HTTPException(409, "Your papers changed. Please review this entry again.")
    row = _row(db, patient_id, body.entry_id) if body.entry_id else None
    if row and (row.profile_version_id != profile.version_id or row.kind != body.kind):
        raise HTTPException(409, "Please keep this report with its original papers and category.")
    name = None
    if body.kind == EntryKind.DOSE:
        medicines = dict(zip(profile.medicine_ids, profile.medicines, strict=True))
        if body.medicine_item_id not in medicines:
            raise HTTPException(422, "Choose a medicine from your current confirmed list.")
        name = medicines[body.medicine_item_id].name_as_written
    return name, row


class PreviewOut(BaseModel):
    entry: EntryIn
    medicine_name: str | None
    tier: int
    message: str
    preview_token: str


@router.post("/patients/{patient_id}/memory/preview", response_model=PreviewOut)
@traced_route("memory")
def preview_entry(
    patient_id: str,
    body: EntryIn,
    _access: Owner,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    llm: MemoryLLM,
    response: Response,
) -> PreviewOut:
    response.headers["Cache-Control"] = "no-store"
    profile = _profile(db, patient_id)
    name, row = _check_entry(db, patient_id, body, profile)
    safety_text = (
        body.text if name is None else f"I report a {body.dose_status.lower()} dose of {name}."
    )
    metered = MeteredLLM(llm, UsageRecorder(db.get_bind()), patient_id=patient_id, user_id=user.id)
    model: LLM = DeadlineLLM(metered, time.monotonic() + settings.question_deadline_seconds)
    trace = get_trace()
    gate = run_gate(
        safety_text,
        safety_context(profile),
        llm=model if trace is None else TracingLLM(model, trace),
        settings=settings,
    )
    message = gate.fixed_reply or "Review your entry below. Nothing has been saved yet."
    if gate.tier == Tier.CARE_TEAM:
        contact = profile.care_team[0] if profile.care_team else None
        message = care_team_line(
            contact.name if contact else None,
            contact.phone if contact else None,
            contact.hours if contact else None,
        )
    revision = row.updated_at.isoformat() if row else None
    return PreviewOut(
        entry=body,
        medicine_name=name,
        tier=gate.tier,
        message=message,
        preview_token=issue_preview(body, patient_id, user.id, gate.tier, revision, settings),
    )


def _save(
    patient_id: str,
    body: SaveEntryIn,
    kind: EntryKind,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    response: Response,
) -> EntryOut:
    response.headers["Cache-Control"] = "no-store"
    entry = EntryIn.model_validate(body.model_dump(exclude={"preview_token"}))
    if entry.kind != kind:
        raise HTTPException(422, "The entry category does not match this log.")
    name, row = _check_entry(db, patient_id, entry, _profile(db, patient_id))
    revision = row.updated_at.isoformat() if row else None
    try:
        preview = verify_preview(body.preview_token, entry, patient_id, user.id, revision, settings)
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    db.exec(
        delete(MemoryConfirmation).where(
            MemoryConfirmation.patient_id == patient_id,
            MemoryConfirmation.expires_at <= int(utc_now().timestamp()),
        )
    )
    if db.exec(
        select(MemoryConfirmation).where(
            MemoryConfirmation.patient_id == patient_id,
            MemoryConfirmation.id == preview["nonce"],
        )
    ).first():
        raise HTTPException(409, "This entry was already confirmed.")
    is_new = row is None
    if is_new:
        count = db.exec(
            select(func.count())
            .select_from(PatientMemoryEntry)
            .where(PatientMemoryEntry.patient_id == patient_id)
        ).one()
        if count >= settings.memory_max_entries:
            raise HTTPException(409, "Your log is full. Remove an old entry before adding another.")
        row = PatientMemoryEntry(
            patient_id=patient_id,
            user_id=user.id,
            profile_version_id=entry.profile_version_id,
            kind=kind,
            occurred_at=entry.occurred_at,
            safety_tier=preview["tier"],
            confirmation_id=preview["nonce"],
        )
    values = {
        "text": entry.text,
        "occurred_at": entry.occurred_at,
        "medicine_item_id": entry.medicine_item_id,
        "medicine_name": name,
        "dose_status": entry.dose_status,
        "safety_tier": preview["tier"],
        "confirmation_id": preview["nonce"],
        "updated_at": utc_now(),
    }
    try:
        db.add(
            MemoryConfirmation(
                id=preview["nonce"], patient_id=patient_id, expires_at=preview["expires"]
            )
        )
        if is_new:
            for key, value in values.items():
                setattr(row, key, value)
            db.add(row)
        else:
            # A second tab cannot overwrite a correction made after its preview.
            changed = db.exec(
                update(PatientMemoryEntry)
                .where(
                    PatientMemoryEntry.patient_id == patient_id,
                    PatientMemoryEntry.id == row.id,
                    PatientMemoryEntry.updated_at == row.updated_at,
                )
                .values(**values)
            )
            if changed.rowcount != 1:
                db.rollback()
                raise HTTPException(409, "This report changed. Please review it again.")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "This entry was already confirmed or is no longer available."
        ) from None
    db.refresh(row)
    return entry_out(row)


@router.post("/patients/{patient_id}/symptoms", response_model=EntryOut, status_code=201)
@traced_route("memory")
def save_symptom(
    patient_id: str,
    body: SaveEntryIn,
    _access: Owner,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    response: Response,
) -> EntryOut:
    return _save(patient_id, body, EntryKind.SYMPTOM, user, db, settings, response)


@router.post("/patients/{patient_id}/doses", response_model=EntryOut, status_code=201)
@traced_route("memory")
def save_dose(
    patient_id: str,
    body: SaveEntryIn,
    _access: Owner,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    response: Response,
) -> EntryOut:
    return _save(patient_id, body, EntryKind.DOSE, user, db, settings, response)


@router.post("/patients/{patient_id}/questions", response_model=EntryOut, status_code=201)
@traced_route("memory")
def save_question(
    patient_id: str,
    body: SaveEntryIn,
    _access: Owner,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    response: Response,
) -> EntryOut:
    return _save(patient_id, body, EntryKind.QUESTION, user, db, settings, response)


@router.get("/patients/{patient_id}/memory", response_model=list[EntryOut])
@traced_route("memory")
def get_memory(
    patient_id: str, _access: Owner, db: DbSession, response: Response
) -> list[EntryOut]:
    response.headers["Cache-Control"] = "no-store"
    return read_entries(db, patient_id)


@router.get("/patients/{patient_id}/questions", response_model=list[EntryOut])
@traced_route("memory")
def get_questions(
    patient_id: str, _access: Owner, db: DbSession, response: Response
) -> list[EntryOut]:
    response.headers["Cache-Control"] = "no-store"
    profile = _profile(db, patient_id)
    return [
        entry
        for entry in read_entries(db, patient_id, version_id=profile.version_id)
        if entry.kind == EntryKind.QUESTION
    ]


@router.delete("/patients/{patient_id}/memory/{entry_id}", status_code=204)
@traced_route("memory")
def delete_entry(
    patient_id: str,
    entry_id: str,
    _access: Owner,
    db: DbSession,
    confirm: Annotated[bool, Query()] = False,
) -> Response:
    if not confirm:
        raise HTTPException(400, "Please confirm that you want to forget this entry.")
    db.delete(_row(db, patient_id, entry_id))
    db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.delete("/patients/{patient_id}/memory", status_code=204)
@traced_route("memory")
def delete_memory(
    patient_id: str, _access: Owner, db: DbSession, confirm: Annotated[bool, Query()] = False
) -> Response:
    if not confirm:
        raise HTTPException(400, "Please confirm that you want to forget all logged reports.")
    db.exec(delete(PatientMemoryEntry).where(PatientMemoryEntry.patient_id == patient_id))
    db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
