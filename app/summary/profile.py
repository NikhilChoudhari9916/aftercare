import json
from datetime import date, datetime

from pydantic import BaseModel
from sqlmodel import Session, select

from app.documents.changes import change_notices
from app.extraction.missed_lines import MissedLine
from app.extraction.schema import (
    ExtractedAlert,
    ExtractedAllergy,
    ExtractedContact,
    ExtractedDietLimit,
    ExtractedFollowUp,
    ExtractedMedication,
    ExtractedPendingResult,
    ExtractedWarningSign,
)
from app.models import (
    PossibleMissedLine,
    ProfileItem,
    ProfileStatus,
    ProfileVersion,
    RetrievalState,
)


class ConfirmedProfile(BaseModel):
    """What the patient confirmed, and nothing else. Summary, schedule and calendar read this."""

    version_id: str
    version: int
    confirmed_at: datetime | None
    discharge_date: date | None
    medicines: list[ExtractedMedication]
    warning_signs: list[ExtractedWarningSign]
    follow_ups: list[ExtractedFollowUp]
    care_team: list[ExtractedContact]
    diet_limits: list[ExtractedDietLimit]
    # Shown as the papers state them. Nothing is ever checked against the medicines (ADR-0050).
    allergies: list[ExtractedAllergy] = []
    pending_results: list[ExtractedPendingResult] = []
    alerts: list[ExtractedAlert] = []
    # Lines with a dose that were not extracted; shown on the Summary too (ADR-0051).
    possible_missed_lines: list[MissedLine] = []
    # The database IDs of the medicines and follow-ups above, in the same order. The patient's
    # plan (reminder times, visit choices) is attached to these (ADR-0042).
    review_notices: list[str] = []
    # True only when edits exist but their history cannot be recovered (legacy profiles): then
    # every clinical item is withheld and Ask shows the notices instead of answering (ADR-0066).
    review_blocks_answers: bool = False
    medicine_ids: list[str] = []
    follow_up_ids: list[str] = []


def _discharge_date(text: str | None) -> date | None:
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None  # the model wrote something that is not a date; show nothing rather than guess


def load_confirmed_profile(db: Session, patient_id: str) -> ConfirmedProfile | None:
    """The newest confirmed version for this patient, or None if nothing is confirmed yet."""
    version = db.exec(
        select(ProfileVersion)
        .where(
            ProfileVersion.patient_id == patient_id,
            ProfileVersion.status == ProfileStatus.CONFIRMED,
        )
        .order_by(ProfileVersion.version.desc())
    ).first()
    if version is None:
        return None

    items = db.exec(
        select(ProfileItem)
        .where(
            ProfileItem.profile_version_id == version.id,
            ProfileItem.patient_id == patient_id,
            ProfileItem.confirmed == True,  # noqa: E712  (SQL comparison, not a Python truth test)
        )
        .order_by(ProfileItem.section, ProfileItem.position)
    ).all()

    notices, changed_ids = change_notices(db, version)
    if notices:
        # A disputed edit must not silently become an instruction in a schedule or summary.
        # Missing historical edits cannot be reconstructed, so withhold all legacy items.
        items = [item for item in items if item.id not in changed_ids] if changed_ids else []

    state = db.get(RetrievalState, version.id)
    original_text_allowed = (
        state is not None and state.patient_id == patient_id and state.include_document_text
    )

    def section(name: str) -> list[dict]:
        data = [json.loads(item.data) for item in items if item.section == name]
        if not original_text_allowed:
            # Confirmation can correct a field without changing its old source quote. Keep
            # that quote in storage for review, but never give it to tools or validators.
            data = [{**entry, "source_quote": ""} for entry in data]
        return data

    def ids(name: str) -> list[str]:
        return [item.id for item in items if item.section == name]

    return ConfirmedProfile(
        review_notices=notices,
        review_blocks_answers=bool(notices) and not changed_ids,
        version_id=version.id,
        version=version.version,
        confirmed_at=version.confirmed_at,
        discharge_date=_discharge_date(version.discharge_date),
        medicines=section("medicines"),
        warning_signs=section("warning_signs"),
        follow_ups=section("follow_ups"),
        care_team=section("care_team"),
        diet_limits=section("diet_limits"),
        allergies=section("allergies"),
        pending_results=section("pending_results"),
        alerts=section("alerts"),
        possible_missed_lines=[
            MissedLine(page=line.page, excerpt=line.excerpt)
            for line in db.exec(
                select(PossibleMissedLine)
                .where(
                    PossibleMissedLine.patient_id == patient_id,
                    PossibleMissedLine.profile_version_id == version.id,
                )
                .order_by(PossibleMissedLine.page)
            ).all()
        ],
        medicine_ids=ids("medicines"),
        follow_up_ids=ids("follow_ups"),
    )
