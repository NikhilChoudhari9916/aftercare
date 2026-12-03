"""Visit preparation uses original quotations and labelled reports; it makes no clinical claims."""

import re

from pydantic import BaseModel
from sqlmodel import Session, select

from app.memory.records import EntryKind, EntryOut, read_entries
from app.models import DocumentPage, ProfileVersion
from app.summary.choices import VisitChoice
from app.summary.plan import load_plan
from app.summary.profile import ConfirmedProfile


class PaperVisit(BaseModel):
    item_id: str
    text: str
    page: int


class ChosenVisit(BaseModel):
    item_id: str
    choice: VisitChoice
    provenance: str = "patient_choice"


class MedicineOption(BaseModel):
    item_id: str
    name: str


class VisitPrep(BaseModel):
    profile_version_id: str
    paper_visits: list[PaperVisit]
    visit_choices: list[ChosenVisit]
    symptoms: list[EntryOut]
    doses: list[EntryOut]
    questions: list[EntryOut]
    medicines: list[MedicineOption]
    review_notices: list[str]


def build_visit_prep(db: Session, patient_id: str, profile: ConfirmedProfile) -> VisitPrep:
    version = db.exec(
        select(ProfileVersion).where(
            ProfileVersion.patient_id == patient_id,
            ProfileVersion.id == profile.version_id,
        )
    ).one()
    pages = {
        page.number: page.text
        for page in db.exec(
            select(DocumentPage).where(
                DocumentPage.patient_id == patient_id,
                DocumentPage.document_id == version.document_id,
            )
        ).all()
    }
    visits = []
    notices = list(profile.review_notices)
    for item_id, follow_up in zip(profile.follow_up_ids, profile.follow_ups, strict=True):
        words = follow_up.source_quote.split()
        # Whitespace may differ in a PDF; all other characters and their order must match.
        match = (
            re.search(
                r"\s+".join(re.escape(word) for word in words), pages.get(follow_up.source_page, "")
            )
            if words
            else None
        )
        if match:
            visits.append(
                PaperVisit(item_id=item_id, text=match.group(), page=follow_up.source_page)
            )
        else:
            notices.append(
                "A visit detail could not be verified against your original papers. "
                "Please check your documents or call your healthcare provider."
            )
    entries = read_entries(db, patient_id, version_id=profile.version_id)
    plan = load_plan(db, patient_id, profile)
    return VisitPrep(
        profile_version_id=profile.version_id,
        paper_visits=visits,
        visit_choices=[
            ChosenVisit(item_id=key, choice=value) for key, value in plan.visits.items()
        ],
        symptoms=[entry for entry in entries if entry.kind == EntryKind.SYMPTOM],
        doses=[entry for entry in entries if entry.kind == EntryKind.DOSE],
        questions=[entry for entry in entries if entry.kind == EntryKind.QUESTION],
        medicines=[
            MedicineOption(item_id=key, name=medicine.name_as_written)
            for key, medicine in zip(profile.medicine_ids, profile.medicines, strict=True)
        ],
        review_notices=notices,
    )
