"""Visit preparation uses original quotations and labelled reports; it makes no clinical claims."""

from pydantic import BaseModel
from sqlmodel import Session

from app.memory.records import EntryKind, EntryOut, read_entries
from app.summary.choices import VisitChoice
from app.summary.original_visits import original_visits
from app.summary.plan import load_plan
from app.summary.profile import ConfirmedProfile
from app.summary.schedule import follow_up_line


class PaperVisit(BaseModel):
    item_id: str
    text: str
    page: int
    display_text: str | None = None
    clarification: str | None = None


class ChosenVisit(BaseModel):
    item_id: str
    choice: VisitChoice
    provenance: str = "patient_choice"


class MedicineOption(BaseModel):
    item_id: str
    name: str


UNMATCHED_VISITS = (
    "Some visit details could not be matched word for word to your papers, so they are not "
    "quoted here. They are still on your Schedule page; check your papers for the full details."
)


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
    rows = {row.item_id: row for row in original_visits(db, patient_id, profile)}
    visits = []
    notices = list(profile.review_notices)
    for follow_up in profile.follow_ups:
        line = follow_up_line(follow_up, discharge_date=profile.discharge_date)
        if line.review_note and line.review_note not in notices:
            notices.append(line.review_note)
    unmatched = 0
    seen = set()
    for item_id in profile.follow_up_ids:
        if item_id in rows:
            row = rows[item_id]
            identity = (row.page, row.text)
            if identity not in seen:
                visits.append(
                    PaperVisit(
                        item_id=item_id,
                        text=row.text,
                        page=row.page,
                        display_text=row.display_text,
                        clarification=row.clarification,
                    )
                )
                seen.add(identity)
        else:
            unmatched += 1
    if unmatched:
        # One calm line, not one alarm per visit: the visit is still on the Schedule page.
        notices.append(UNMATCHED_VISITS)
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
