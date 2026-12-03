"""Confirmed patient reports. Never document evidence, embeddings, or diagnostic conclusions."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlmodel import Session, select

from app.models import PatientMemoryEntry


class EntryKind(StrEnum):
    SYMPTOM = "SYMPTOM"
    DOSE = "DOSE"
    QUESTION = "QUESTION"


class EntryIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    profile_version_id: str = Field(min_length=1, max_length=100)
    kind: EntryKind
    occurred_at: datetime
    text: str = Field(default="", max_length=500)
    medicine_item_id: str | None = Field(default=None, max_length=100)
    dose_status: Literal["TAKEN", "MISSED"] | None = None
    entry_id: str | None = Field(default=None, max_length=100)

    @field_validator("occurred_at")
    @classmethod
    def explicit_time_zone(cls, value: datetime) -> datetime:
        if value.utcoffset() is None:
            raise ValueError("Please include a time zone.")
        try:
            value = value.astimezone(UTC)
        except OverflowError:
            raise ValueError("Please choose a valid date and time.") from None
        if value > datetime.now(UTC):
            raise ValueError("Please choose a time that has already happened.")
        return value

    @model_validator(mode="after")
    def fields_match_kind(self) -> Self:
        if self.kind == EntryKind.DOSE:
            if not self.medicine_item_id or not self.dose_status or self.text:
                raise ValueError("Choose a medicine and taken or missed; no dose instructions.")
        elif not self.text or self.medicine_item_id is not None or self.dose_status is not None:
            raise ValueError("Please enter your own words, without medicine-log fields.")
        return self


class SaveEntryIn(EntryIn):
    preview_token: str = Field(min_length=1, max_length=4096)


class EntryOut(BaseModel):
    id: str
    profile_version_id: str
    kind: EntryKind
    occurred_at: datetime
    text: str
    medicine_item_id: str | None
    medicine_name: str | None
    dose_status: Literal["TAKEN", "MISSED"] | None
    safety_tier: int
    confirmed_at: datetime
    updated_at: datetime
    provenance: Literal["patient_report"] = "patient_report"


def as_utc(value: datetime) -> datetime:
    # SQLite reads stored UTC datetimes without their tzinfo.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def entry_out(row: PatientMemoryEntry) -> EntryOut:
    return EntryOut(
        id=row.id,
        profile_version_id=row.profile_version_id,
        kind=row.kind,
        occurred_at=as_utc(row.occurred_at),
        text=row.text,
        medicine_item_id=row.medicine_item_id,
        medicine_name=row.medicine_name,
        dose_status=row.dose_status,
        safety_tier=row.safety_tier,
        confirmed_at=as_utc(row.confirmed_at),
        updated_at=as_utc(row.updated_at),
    )


def read_entries(db: Session, patient_id: str, *, version_id: str | None = None) -> list[EntryOut]:
    query = select(PatientMemoryEntry).where(PatientMemoryEntry.patient_id == patient_id)
    if version_id is not None:
        query = query.where(PatientMemoryEntry.profile_version_id == version_id)
    rows = db.exec(query.order_by(PatientMemoryEntry.occurred_at, PatientMemoryEntry.id)).all()
    return [entry_out(row) for row in rows]
