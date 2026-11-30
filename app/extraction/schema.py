from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class MedStatus(StrEnum):
    NEW = "NEW"
    CHANGED = "CHANGED"
    STOPPED = "STOPPED"
    CONTINUED = "CONTINUED"
    AS_NEEDED = "AS_NEEDED"
    # Held for now but may start again (ADR-0049). Not STOPPED, which means finished.
    PAUSED = "PAUSED"
    # The paper gives no status. Better than a guess that looks like the paper's own words.
    NOT_STATED = "NOT_STATED"


class Sourced(BaseModel):
    """Every extracted fact points back to the exact words it came from."""

    source_quote: str = Field(description="Exact words copied from the document")
    source_page: int = Field(description="Page number from the page marker, starting at 1")


class ExtractedMedication(Sourced):
    name_as_written: str = Field(description="Generic name as the document writes it")
    other_names: list[str] = Field(description="Brand names or other names written for it")
    dose: str | None = Field(description="Strength as written, such as 40 mg")
    frequency: str | None = Field(description="How often, as the document writes it")
    timing: str | None = Field(description="Time of day or with food, if the document says")
    status: MedStatus
    as_needed: bool = Field(description="True if taken only when needed")
    change_note: str | None = Field(description="The document's own words about what changed")
    end_date: str | None = Field(description="YYYY-MM-DD only if the document states it")


class ExtractedWarningSign(Sourced):
    text: str
    tier: Literal["CALL_911", "CALL_CARE_TEAM"]


class ExtractedFollowUp(Sourced):
    what: str
    when: str = Field(description="When, as the document writes it")
    with_whom: str | None


class ExtractedContact(Sourced):
    name: str
    phone: str
    hours: str | None


class ExtractedDietLimit(Sourced):
    text: str


class ExtractedAllergy(Sourced):
    text: str = Field(
        description="An allergy and its reaction as written, or the document's words for none"
    )


class ExtractedPendingResult(Sourced):
    what: str = Field(description="A test whose result was not back at discharge, as written")
    who_follows_up: str | None = Field(
        description="Who gives the result or how the patient will hear, as written"
    )


class ExtractedAlert(Sourced):
    text: str = Field(description="A special precaution the document flags, in its own words")


class ExtractedProfile(BaseModel):
    discharge_date: str | None = Field(description="YYYY-MM-DD if the document states it")
    medicines: list[ExtractedMedication]
    warning_signs: list[ExtractedWarningSign]
    follow_ups: list[ExtractedFollowUp]
    care_team: list[ExtractedContact]
    diet_limits: list[ExtractedDietLimit]
    allergies: list[ExtractedAllergy]
    pending_results: list[ExtractedPendingResult]
    alerts: list[ExtractedAlert]


class ExtractedNote(Sourced):
    """An allergy, a pending test or a special precaution, in one list for the model to fill.

    The model service refuses a schema with a separate list for each (its compiled grammar is too
    large), so the model fills one list and `to_profile` splits it (ADR-0050).
    """

    kind: Literal["ALLERGY", "PENDING_RESULT", "ALERT"]
    text: str = Field(
        description="The allergy, the test, or the precaution, as the document writes it"
    )
    who_follows_up: str | None = Field(
        description="PENDING_RESULT only: who gives the result or how the patient will hear"
    )


class ExtractionResult(BaseModel):
    """What the model fills in. Keep it small: see ExtractedNote. Code turns it into a profile."""

    discharge_date: str | None = Field(description="YYYY-MM-DD if the document states it")
    medicines: list[ExtractedMedication]
    warning_signs: list[ExtractedWarningSign]
    follow_ups: list[ExtractedFollowUp]
    care_team: list[ExtractedContact]
    diet_limits: list[ExtractedDietLimit]
    notes: list[ExtractedNote]


def to_profile(result: ExtractionResult) -> ExtractedProfile:
    """Split the one notes list into allergies, pending results and special notes, in order."""

    def of_kind(kind: str) -> list[ExtractedNote]:
        return [note for note in result.notes if note.kind == kind]

    return ExtractedProfile(
        discharge_date=result.discharge_date,
        medicines=result.medicines,
        warning_signs=result.warning_signs,
        follow_ups=result.follow_ups,
        care_team=result.care_team,
        diet_limits=result.diet_limits,
        allergies=[
            ExtractedAllergy(text=n.text, source_quote=n.source_quote, source_page=n.source_page)
            for n in of_kind("ALLERGY")
        ],
        pending_results=[
            ExtractedPendingResult(
                what=n.text,
                who_follows_up=n.who_follows_up,
                source_quote=n.source_quote,
                source_page=n.source_page,
            )
            for n in of_kind("PENDING_RESULT")
        ],
        alerts=[
            ExtractedAlert(text=n.text, source_quote=n.source_quote, source_page=n.source_page)
            for n in of_kind("ALERT")
        ],
    )


def from_profile(profile: ExtractedProfile) -> ExtractionResult:
    """The other way round: what a model would have filled in to give this profile."""
    notes = [
        ExtractedNote(
            kind="ALLERGY",
            text=a.text,
            who_follows_up=None,
            source_quote=a.source_quote,
            source_page=a.source_page,
        )
        for a in profile.allergies
    ]
    notes += [
        ExtractedNote(
            kind="PENDING_RESULT",
            text=p.what,
            who_follows_up=p.who_follows_up,
            source_quote=p.source_quote,
            source_page=p.source_page,
        )
        for p in profile.pending_results
    ]
    notes += [
        ExtractedNote(
            kind="ALERT",
            text=a.text,
            who_follows_up=None,
            source_quote=a.source_quote,
            source_page=a.source_page,
        )
        for a in profile.alerts
    ]
    return ExtractionResult(
        discharge_date=profile.discharge_date,
        medicines=profile.medicines,
        warning_signs=profile.warning_signs,
        follow_ups=profile.follow_ups,
        care_team=profile.care_team,
        diet_limits=profile.diet_limits,
        notes=notes,
    )


SECTION_MODELS: dict[str, type[Sourced]] = {
    "medicines": ExtractedMedication,
    "warning_signs": ExtractedWarningSign,
    "follow_ups": ExtractedFollowUp,
    "care_team": ExtractedContact,
    "diet_limits": ExtractedDietLimit,
    "allergies": ExtractedAllergy,
    "pending_results": ExtractedPendingResult,
    "alerts": ExtractedAlert,
}
SOURCED_SECTIONS = tuple(SECTION_MODELS)
