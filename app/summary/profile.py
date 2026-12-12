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
    ProfileChange,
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
    # Only for a legacy profile whose edit history is missing: then every clinical item is
    # withheld and Ask shows these instead of answering (ADR-0066).
    review_notices: list[str] = []
    review_blocks_answers: bool = False
    # What the patient changed, in plain words. Never blocks anything: the edited items above
    # carry the patient's own values, which are taken as the truth (ADR-0075).
    edit_notes: list[str] = []
    # The database IDs of the medicines and follow-ups above, in the same order. The patient's
    # plan (reminder times, visit choices) is attached to these (ADR-0042).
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
    # What the patient entered is taken as the truth (ADR-0075): an edited item keeps its new
    # values and stays in. Only missing edit history (a legacy profile) withholds everything.
    legacy = bool(notices) and not changed_ids
    if legacy:
        items = []
    else:
        # Something the patient removed never comes back, even if a row for it survived.
        removed = set(
            db.exec(
                select(ProfileChange.item_id).where(
                    ProfileChange.patient_id == patient_id,
                    ProfileChange.profile_version_id == version.id,
                    ProfileChange.after_data == None,  # noqa: E711  (SQL comparison)
                )
            ).all()
        )
        items = [item for item in items if item.id not in removed]

    state = db.get(RetrievalState, version.id)
    original_text_allowed = (
        state is not None and state.patient_id == patient_id and state.include_document_text
    )

    def section(name: str) -> list[dict]:
        data = []
        for item in items:
            if item.section != name:
                continue
            entry = json.loads(item.data)
            if not original_text_allowed and (item.id in changed_ids or not changed_ids):
                # Confirmation can correct a field without changing its old source quote. Keep
                # that quote in storage for review, but never give it to tools or validators.
                # An item the patient did not touch keeps its quote.
                entry = {**entry, "source_quote": ""}
            data.append(entry)
        return data

    def ids(name: str) -> list[str]:
        return [item.id for item in items if item.section == name]

    return ConfirmedProfile(
        review_notices=notices if legacy else [],
        review_blocks_answers=legacy,
        edit_notes=notices if changed_ids else [],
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
