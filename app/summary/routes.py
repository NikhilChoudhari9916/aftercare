from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.auth.dependencies import AppSettings, CurrentUser, DbSession, require_access
from app.documents.deps import get_llm_or_503
from app.extraction.injection_scan import PATTERNS
from app.llm import LLM
from app.models import PatientAccess, Role
from app.qa.abbreviation_answers import paper_abbreviations
from app.summary.calendar_export import TitleStyle, build_ics
from app.summary.paper_purposes import paper_purposes
from app.summary.plan import PlanError, PlanIn, load_plan, save_plan, validate_plan
from app.summary.profile import ConfirmedProfile, load_confirmed_profile
from app.summary.reminder_time import interpret_time
from app.summary.schedule import Schedule, Slot, build_schedule
from app.summary.summary import AbbreviationNote, Summary, build_summary
from app.tools.paper_medicines import medicine_table_entries
from app.tools.registry import NoInput, ToolContext, ToolError
from app.tracing import get_trace, traced_route
from app.tracing_llm import TracingLLM
from app.usage import MeteredLLM, UsageRecorder

router = APIRouter()

# An aide may read the schedule only (ADR-0060): nothing else about the papers.
Reader = Annotated[PatientAccess, Depends(require_access(Role.OWNER, Role.AIDE))]
# Only the patient chooses their own reminder times and visit plans.
OwnerOnly = Annotated[PatientAccess, Depends(require_access(Role.OWNER))]


def _confirmed(db: DbSession, patient_id: str) -> ConfirmedProfile:
    profile = load_confirmed_profile(db, patient_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="The papers have not been confirmed yet")
    return profile


@router.get("/patients/{patient_id}/summary", response_model=Summary)
@traced_route("summary")
def get_summary(patient_id: str, _access: OwnerOnly, db: DbSession) -> Summary:
    profile = _confirmed(db, patient_id)
    summary = build_summary(profile, date.today())
    try:
        entries = medicine_table_entries(
            ToolContext(db=db, patient_id=patient_id), NoInput()
        ).passages
    except ToolError:
        entries = []
    if _confirmed(db, patient_id).version_id == profile.version_id:
        for card, medicine in zip(summary.medicines, profile.medicines, strict=True):
            names = {name.casefold() for name in (medicine.name_as_written, *medicine.other_names)}
            matched = [
                entry
                for entry in entries
                if entry.name.casefold() in names
                and not any(pattern.search(entry.text) for pattern in PATTERNS.values())
            ]
            if len(matched) == 1:
                card.instruction_quote = matched[0].text
    summary.medicine_purposes = paper_purposes(db, patient_id)
    summary.abbreviation_notes = [
        AbbreviationNote(**entry) for entry in paper_abbreviations(db, patient_id)
    ]
    return summary


@router.get("/patients/{patient_id}/schedule", response_model=Schedule)
@traced_route("schedule")
def get_schedule(patient_id: str, _access: Reader, db: DbSession) -> Schedule:
    profile = _confirmed(db, patient_id)
    return build_schedule(profile, load_plan(db, patient_id, profile), date.today())


@router.put("/patients/{patient_id}/plan", response_model=Schedule)
@traced_route("plan")
def put_plan(patient_id: str, plan: PlanIn, _access: OwnerOnly, db: DbSession) -> Schedule:
    """Save the patient's reminder times and visit plans, all at once (ADR-0042)."""
    profile = _confirmed(db, patient_id)
    try:
        checked = validate_plan(profile, plan, today=date.today())
    except PlanError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    save_plan(db, patient_id, profile, checked)
    return build_schedule(profile, checked, date.today())


class ReminderTimeIn(BaseModel):
    slot: Slot
    text: str = Field(min_length=1)


class ReminderTimeOut(BaseModel):
    time: str | None  # a dropdown option such as "07:30", or None when the words gave no time


@router.post("/patients/{patient_id}/reminder-time", response_model=ReminderTimeOut)
@traced_route("reminder_time")
def read_reminder_time(
    patient_id: str,
    body: ReminderTimeIn,
    _access: OwnerOnly,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    llm: Annotated[LLM, Depends(get_llm_or_503)],
) -> ReminderTimeOut:
    """Read a time from the patient's own words (ADR-0057). It only proposes: nothing is saved.

    The patient sees the time in the dropdown and confirms it with Save, and plain code checks it
    again when the plan is saved."""
    text = body.text.strip()
    if not text or len(text) > settings.reminder_time_max_chars:
        raise HTTPException(
            status_code=422,
            detail=f"Please keep it under {settings.reminder_time_max_chars} characters.",
        )
    metered = MeteredLLM(llm, UsageRecorder(db.get_bind()), patient_id=patient_id, user_id=user.id)
    trace = get_trace()
    model = metered if trace is None else TracingLLM(metered, trace)
    return ReminderTimeOut(time=interpret_time(model, settings, body.slot, text))


@router.get("/patients/{patient_id}/schedule.ics")
@traced_route("calendar")
def get_calendar(
    patient_id: str,
    _access: OwnerOnly,
    db: DbSession,
    titles: Annotated[TitleStyle, Query()] = "private",
) -> Response:
    profile = _confirmed(db, patient_id)
    if profile.review_notices:
        raise HTTPException(
            status_code=409,
            detail="Please check your documents or call your healthcare provider "
            "before downloading reminders for a profile with changes needing review.",
        )
    ics = build_ics(
        build_schedule(profile, load_plan(db, patient_id, profile), date.today()),
        patient_id,
        today=date.today(),
        now=datetime.now(UTC),
        discharge_date=profile.discharge_date,
        titles=titles,
    )
    return Response(
        content=ics,
        media_type="text/calendar",
        headers={
            "Content-Disposition": 'attachment; filename="aftercare-reminders.ics"',
            "Cache-Control": "no-store",
        },
    )
