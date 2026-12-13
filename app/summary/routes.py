from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.auth.dependencies import AppSettings, CurrentUser, DbSession, require_access
from app.documents.deps import get_llm_or_503
from app.llm import LLM
from app.models import PatientAccess, ProfileVersion, Role
from app.qa.abbreviation_answers import paper_abbreviations
from app.summary.calendar_export import TitleStyle, build_ics
from app.summary.original_medicines import original_instructions
from app.summary.original_warnings import with_original_warning_context
from app.summary.paper_purposes import paper_purposes
from app.summary.plan import PlanError, PlanIn, load_plan, save_plan, validate_plan
from app.summary.profile import ConfirmedProfile, load_confirmed_profile
from app.summary.reminder_time import interpret_time
from app.summary.schedule import Schedule, Slot, build_schedule
from app.summary.summary import AbbreviationNote, Summary, build_summary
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


def _schedule(db, patient_id, profile, plan) -> Schedule:
    schedule = build_schedule(profile, plan, date.today())
    quotes = original_instructions(db, db.get(ProfileVersion, profile.version_id))
    for line in [
        *schedule.plan_medicines,
        *schedule.as_needed,
        *schedule.stopped,
        *schedule.paused,
        *schedule.finished,
        *schedule.needs_last_day,
    ]:
        line.instruction_quote = quotes.get(line.item_id)
    # Pydantic may copy nested models, so enrich each returned list explicitly.
    for dose in schedule.daily:
        for line in dose.medicines:
            line.instruction_quote = quotes.get(line.item_id)
    for line in schedule.needs_timing:
        line.instruction_quote = quotes.get(line.item_id)
    return schedule


@router.get("/patients/{patient_id}/summary", response_model=Summary)
@traced_route("summary")
def get_summary(patient_id: str, _access: OwnerOnly, db: DbSession) -> Summary:
    profile = _confirmed(db, patient_id)
    summary = build_summary(with_original_warning_context(db, patient_id, profile), date.today())
    quotes = original_instructions(db, db.get(ProfileVersion, profile.version_id))
    if _confirmed(db, patient_id).version_id == profile.version_id:
        for card, key in zip(summary.medicines, profile.medicine_ids, strict=True):
            card.instruction_quote = quotes.get(key)
    summary.medicine_purposes = paper_purposes(db, patient_id)
    summary.abbreviation_notes = [
        AbbreviationNote(**entry) for entry in paper_abbreviations(db, patient_id)
    ]
    return summary


@router.get("/patients/{patient_id}/schedule", response_model=Schedule)
@traced_route("schedule")
def get_schedule(patient_id: str, _access: Reader, db: DbSession) -> Schedule:
    profile = _confirmed(db, patient_id)
    return _schedule(db, patient_id, profile, load_plan(db, patient_id, profile))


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
    return _schedule(db, patient_id, profile, checked)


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
        _schedule(db, patient_id, profile, load_plan(db, patient_id, profile)),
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
