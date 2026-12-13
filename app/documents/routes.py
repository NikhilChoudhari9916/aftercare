import json
import logging
from datetime import date
from functools import partial
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel, ValidationError
from sqlmodel import Session, select

from app.auth.dependencies import AppSettings, CurrentUser, DbSession, check_access, require_access
from app.documents.changes import change_notices
from app.documents.deps import get_job_runner, get_llm_or_503
from app.extraction.missed_lines import MissedLine
from app.extraction.schema import SECTION_MODELS, ExtractedMedication
from app.ingestion.pdf_reader import PdfError, read_pdf
from app.jobs.extraction import run_extraction_job
from app.jobs.messages import friendly_error
from app.jobs.runner import JobRunner, QueueFull
from app.llm import LLM
from app.models import (
    Document,
    Job,
    JobStatus,
    JobType,
    PatientAccess,
    PossibleMissedLine,
    ProfileChange,
    ProfileItem,
    ProfileStatus,
    ProfileVersion,
    RetrievalState,
    Role,
    utc_now,
)
from app.qa.factory import warm_patient_index
from app.qa.index import index_patient
from app.storage import save_pdf
from app.summary.courses import CourseState, course_days, course_state
from app.summary.original_medicines import original_instructions
from app.tracing import get_trace
from app.tracing_llm import TracingLLM
from app.usage import MeteredLLM, UsageRecorder

logger = logging.getLogger(__name__)
router = APIRouter()

Runner = Annotated[JobRunner, Depends(get_job_runner)]
Llm = Annotated[LLM, Depends(get_llm_or_503)]
OwnerAccess = Annotated[PatientAccess, Depends(require_access(Role.OWNER))]


class UploadResponse(BaseModel):
    job_id: str
    document_id: str


class JobOut(BaseModel):
    id: str
    type: str
    status: str
    step: str | None
    error_code: str | None
    message: str | None
    document_id: str | None


class ItemOut(BaseModel):
    id: str
    section: str
    position: int
    data: dict[str, Any]
    quote_status: str
    confirmed: bool
    # For a medicine: its last day has passed, or its papers give a length but no last day.
    course: CourseState | None = None
    # A course's length in days when it has no last day (ADR-0078), so the patient's first day
    # at home can give the last day.
    course_days: int | None = None
    instruction_quote: str | None = None


class FlagOut(BaseModel):
    page: int
    kind: str
    excerpt: str


class ExtractionOut(BaseModel):
    version_id: str
    version: int
    status: str
    discharge_date: str | None
    injection_flags: list[FlagOut]
    items: list[ItemOut]
    review_notices: list[str] = []
    possible_missed_lines: list[MissedLine] = []


class ItemDecision(BaseModel):
    id: str
    action: Literal["confirm", "remove"]
    data: dict[str, Any] | None = None


class ProfileDecision(BaseModel):
    version_id: str
    items: list[ItemDecision]
    # The patient says they looked at the lines flagged as possibly missed (ADR-0051).
    acknowledged_missed_lines: bool = False


MISSED_LINES_REQUIRED = (
    "Please look at the lines we flagged in your papers, then tick the box to say you did."
)


def _missed_lines(db: Session, version: ProfileVersion) -> list[PossibleMissedLine]:
    return list(
        db.exec(
            select(PossibleMissedLine)
            .where(
                PossibleMissedLine.patient_id == version.patient_id,
                PossibleMissedLine.profile_version_id == version.id,
            )
            .order_by(PossibleMissedLine.page)
        ).all()
    )


def _course_days(item: ProfileItem, data: dict[str, Any]) -> int | None:
    if item.section != "medicines":
        return None
    try:
        return course_days(ExtractedMedication.model_validate(data))
    except ValidationError:
        return None


def _course(item: ProfileItem, data: dict[str, Any]) -> CourseState | None:
    if item.section != "medicines":
        return None
    try:
        return course_state(ExtractedMedication.model_validate(data), date.today())
    except ValidationError:
        return None


def _extraction_out(db: Session, version: ProfileVersion) -> ExtractionOut:
    items = db.exec(
        select(ProfileItem)
        .where(ProfileItem.profile_version_id == version.id)
        .order_by(ProfileItem.section, ProfileItem.position)
    ).all()
    instructions = original_instructions(db, version)
    return ExtractionOut(
        review_notices=change_notices(db, version)[0],
        version_id=version.id,
        version=version.version,
        status=version.status,
        discharge_date=version.discharge_date,
        injection_flags=[FlagOut(**flag) for flag in json.loads(version.injection_flags)],
        possible_missed_lines=[
            MissedLine(page=line.page, excerpt=line.excerpt) for line in _missed_lines(db, version)
        ],
        items=[
            ItemOut(
                id=item.id,
                section=item.section,
                position=item.position,
                data=json.loads(item.data),
                instruction_quote=instructions.get(item.id),
                quote_status=item.quote_status,
                confirmed=item.confirmed,
                course=_course(item, json.loads(item.data)),
                course_days=_course_days(item, json.loads(item.data)),
            )
            for item in items
        ],
    )


@router.post("/documents", status_code=202, response_model=UploadResponse)
async def upload_document(
    patient_id: Annotated[str, Form()],
    file: UploadFile,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    runner: Runner,
    llm: Llm,
) -> UploadResponse:
    check_access(db, user, patient_id, (Role.OWNER,))
    if not runner.has_room():  # refused before anything is saved or read
        raise HTTPException(status_code=503, detail=friendly_error("busy"))

    max_bytes = settings.max_pdf_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    try:
        pages = read_pdf(data, max_pages=settings.max_pdf_pages, max_bytes=max_bytes)
    except PdfError as error:
        raise HTTPException(
            status_code=422, detail={"code": error.code, "message": error.friendly_message}
        ) from error

    document = Document(patient_id=patient_id, page_count=len(pages))
    db.add(document)
    db.commit()
    save_pdf(settings.storage_dir, patient_id, document.id, data)

    job = Job(patient_id=patient_id, document_id=document.id, type=JobType.EXTRACT)
    db.add(job)
    db.commit()

    engine = db.get_bind()
    metered = MeteredLLM(llm, UsageRecorder(engine), patient_id=patient_id, user_id=user.id)
    trace = get_trace()  # the job's steps are filed under this upload request (ADR-0064)
    try:
        runner.submit(
            partial(
                run_extraction_job,
                job.id,
                session_factory=lambda: Session(engine),
                llm=metered if trace is None else TracingLLM(metered, trace),
                settings=settings,
                trace=trace,
            )
        )
    except QueueFull:
        # Another upload took the last place after the quick check above.
        job.status = JobStatus.FAILED
        job.error_code = "busy"
        job.finished_at = utc_now()
        db.add(job)
        db.commit()
        raise HTTPException(status_code=503, detail=friendly_error("busy")) from None
    return UploadResponse(job_id=job.id, document_id=document.id)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, user: CurrentUser, db: DbSession) -> JobOut:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Not found")
    check_access(db, user, job.patient_id, (Role.OWNER,))
    return JobOut(
        id=job.id,
        type=job.type,
        status=job.status,
        step=job.step,
        error_code=job.error_code,
        message=friendly_error(job.error_code),
        document_id=job.document_id,
    )


@router.get("/patients/{patient_id}/extraction", response_model=ExtractionOut)
def get_extraction(patient_id: str, _access: OwnerAccess, db: DbSession) -> ExtractionOut:
    version = db.exec(
        select(ProfileVersion)
        .where(ProfileVersion.patient_id == patient_id)
        .order_by(ProfileVersion.version.desc())
    ).first()
    if version is None:
        raise HTTPException(status_code=404, detail="No document has been read yet")
    return _extraction_out(db, version)


@router.put("/patients/{patient_id}/profile", response_model=ExtractionOut)
def confirm_profile(
    patient_id: str,
    decision: ProfileDecision,
    _access: OwnerAccess,
    db: DbSession,
    settings: AppSettings,
    runner: Runner,
) -> ExtractionOut:
    """The patient decides on every item. Nothing unconfirmed is ever used (CLAUDE.md section 2)."""
    version = db.get(ProfileVersion, decision.version_id)
    if version is None or version.patient_id != patient_id:
        raise HTTPException(status_code=404, detail="Not found")
    if version.status == ProfileStatus.CONFIRMED:
        raise HTTPException(status_code=409, detail="This profile is already confirmed")

    items = {
        item.id: item
        for item in db.exec(
            select(ProfileItem).where(ProfileItem.profile_version_id == version.id)
        ).all()
    }
    decided = [entry.id for entry in decision.items]
    if len(set(decided)) != len(decided) or set(decided) != set(items):
        raise HTTPException(status_code=422, detail="Please decide on every item exactly once")
    flagged = _missed_lines(db, version)
    if flagged and not decision.acknowledged_missed_lines:
        raise HTTPException(status_code=422, detail=MISSED_LINES_REQUIRED)

    # Validate the entire request before changing any row or recording history.
    prepared: dict[str, str | None] = {}
    for entry in decision.items:
        item = items[entry.id]
        if entry.action == "remove":
            prepared[item.id] = None
        elif entry.data is None:
            prepared[item.id] = item.data
        else:
            try:
                prepared[item.id] = (
                    SECTION_MODELS[item.section].model_validate(entry.data).model_dump_json()
                )
            except ValidationError as error:
                raise HTTPException(
                    status_code=422, detail=f"That change to a {item.section} item is not valid"
                ) from error

    changed = False
    for entry in decision.items:
        item = items[entry.id]
        after = prepared[item.id]
        is_change = after is None or json.loads(after) != json.loads(item.data)
        if is_change:
            changed = True
            db.add(
                ProfileChange(
                    patient_id=patient_id,
                    profile_version_id=version.id,
                    item_id=item.id,
                    section=item.section,
                    before_data=item.data,
                    after_data=after,
                )
            )
        if after is None:
            db.delete(item)
        else:
            item.data = after
            item.confirmed = True
            db.add(item)

    db.add(
        RetrievalState(
            patient_id=patient_id,
            profile_version_id=version.id,
            include_document_text=not changed,
        )
    )
    for line in flagged:
        line.acknowledged = True
        db.add(line)
    version.status = ProfileStatus.CONFIRMED
    version.confirmed_at = utc_now()
    db.add(version)
    db.commit()
    index_patient(db, patient_id)  # make the confirmed papers searchable (CLAUDE.md section 15)
    # Build the meaning vectors in the background, so the first question does not wait for them.
    try:
        runner.submit(
            partial(warm_patient_index, db.get_bind(), settings, patient_id, trace=get_trace())
        )
    except QueueFull:
        # Only a head start: the first question builds the index itself if it is missing.
        logger.info("index warm-up skipped for patient %s: the job queue is full", patient_id)
    return _extraction_out(db, version)
