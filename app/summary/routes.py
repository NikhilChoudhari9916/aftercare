from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.auth.dependencies import DbSession, require_access
from app.models import PatientAccess, Role
from app.summary.calendar_export import TitleStyle, build_ics
from app.summary.plan import PlanError, PlanIn, load_plan, save_plan, validate_plan
from app.summary.profile import ConfirmedProfile, load_confirmed_profile
from app.summary.schedule import Schedule, build_schedule
from app.summary.summary import Summary, build_summary

router = APIRouter()

# An aide may read all three (ADR-0032), so owner and aide are both allowed here.
Reader = Annotated[PatientAccess, Depends(require_access(Role.OWNER, Role.AIDE))]
# Only the patient chooses their own reminder times and visit plans.
OwnerOnly = Annotated[PatientAccess, Depends(require_access(Role.OWNER))]


def _confirmed(db: DbSession, patient_id: str) -> ConfirmedProfile:
    profile = load_confirmed_profile(db, patient_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="The papers have not been confirmed yet")
    return profile


@router.get("/patients/{patient_id}/summary", response_model=Summary)
def get_summary(patient_id: str, _access: Reader, db: DbSession) -> Summary:
    return build_summary(_confirmed(db, patient_id), date.today())


@router.get("/patients/{patient_id}/schedule", response_model=Schedule)
def get_schedule(patient_id: str, _access: Reader, db: DbSession) -> Schedule:
    profile = _confirmed(db, patient_id)
    return build_schedule(profile, load_plan(db, patient_id, profile), date.today())


@router.put("/patients/{patient_id}/plan", response_model=Schedule)
def put_plan(patient_id: str, plan: PlanIn, _access: OwnerOnly, db: DbSession) -> Schedule:
    """Save the patient's reminder times and visit plans, all at once (ADR-0042)."""
    profile = _confirmed(db, patient_id)
    try:
        checked = validate_plan(profile, plan, today=date.today())
    except PlanError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    save_plan(db, patient_id, profile, checked)
    return build_schedule(profile, checked, date.today())


@router.get("/patients/{patient_id}/schedule.ics")
def get_calendar(
    patient_id: str,
    _access: Reader,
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
