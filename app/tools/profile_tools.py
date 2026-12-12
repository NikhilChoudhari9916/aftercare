import re
from datetime import date
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.extraction.schema import ExtractedMedication
from app.qa.abbreviation_answers import KEY as ABBREVIATIONS
from app.qa.sources import SCHEDULE_SOURCE_ID
from app.summary.plan import load_plan
from app.summary.profile import ConfirmedProfile, load_confirmed_profile
from app.summary.schedule import DoseTime, FollowUpLine, MedicineLine, build_schedule
from app.tools.registry import NoInput, Tool, ToolContext, ToolError

MAX_PASSAGES = 4  # CLAUDE.md section 15: keep the top 4 chunks


def confirmed_profile(context: ToolContext) -> ConfirmedProfile:
    """The patient's confirmed papers. Nothing unconfirmed is ever used in an answer."""
    profile = load_confirmed_profile(context.db, context.patient_id)
    if profile is None:
        raise ToolError("The papers have not been confirmed yet.")
    return profile


# --- get_confirmed_medicines ---


class ConfirmedMedicines(BaseModel):
    medicines: list[ExtractedMedication]


def _get_confirmed_medicines(context: ToolContext, _arguments: NoInput) -> ConfirmedMedicines:
    return ConfirmedMedicines(medicines=confirmed_profile(context).medicines)


GET_CONFIRMED_MEDICINES = Tool(
    name="get_confirmed_medicines",
    description=(
        "List every medicine the patient confirmed from their discharge papers: name, other "
        "names, dose, how often, timing, status (NEW, CHANGED, STOPPED, PAUSED, CONTINUED, "
        "AS_NEEDED, NOT_STATED), "
        "end date, the exact quote from the papers and its page. Doses and names come only "
        "from here."
    ),
    input_model=NoInput,
    handler=_get_confirmed_medicines,
)


# --- get_schedule ---


class ScheduleAnswer(BaseModel):
    """The schedule without the planning-form extras, so the model gets a shorter result."""

    daily: list[DoseTime]
    needs_timing: list[MedicineLine]
    as_needed: list[MedicineLine]
    stopped: list[MedicineLine]
    finished: list[MedicineLine]
    needs_last_day: list[MedicineLine]
    follow_ups: list[FollowUpLine]
    # The same schedule in plain sentences, citable as "From your schedule" (ADR-0076).
    id: str = SCHEDULE_SOURCE_ID
    summary: str = ""


def _clock(text: str) -> str:
    """ "21:00" -> "9:00 PM"."""
    hour, minute = (int(part) for part in text.split(":"))
    return f"{(hour % 12) or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


def _day(value: date) -> str:
    return f"{value:%A}, {value:%B} {value.day}, {value.year}"


def _medicine(line: MedicineLine) -> str:
    words = " ".join(part for part in (line.name, line.dose) if part)
    if line.how_often:
        words += f", {line.how_often}"
    if line.end_date:
        words += f", last day {_day(line.end_date)}"
    return words


def schedule_summary(answer: ScheduleAnswer, today: date) -> str:
    """The patient's schedule as plain sentences. Code writes every word from the schedule that
    code built; the times are the patient's own choices or the app's defaults."""
    lines = [f"Today is {_day(today)}. This is the patient's own schedule in AfterCare."]
    for dose in answer.daily:
        names = "; ".join(_medicine(m) for m in dose.medicines)
        lines.append(f"Every day at {_clock(dose.time)} ({dose.label.lower()}): {names}.")
    groups = [
        ("Only when needed, no set time", answer.as_needed),
        ("No reminder time chosen yet", answer.needs_timing),
        ("Stopped or paused, no reminders", answer.stopped),
        ("Course finished, no reminders", answer.finished),
        ("Course length given but no last day yet, no reminders", answer.needs_last_day),
    ]
    for title, medicines in groups:
        if medicines:
            lines.append(f"{title}: " + "; ".join(_medicine(m) for m in medicines) + ".")
    for visit in answer.follow_ups:
        when = visit.when
        if visit.date:
            when = _day(visit.date) + (f" at {_clock(visit.time)}" if visit.time else "")
        who = f" with {visit.with_whom}" if visit.with_whom else ""
        lines.append(f"Visit: {visit.what}, {when}{who}.")
    # The papers' own abbreviations, spelled out from the app's verified key, so an answer may
    # say "shortness of breath" for the papers' "SOB" and stay backed by this source.
    text = "\n".join(lines)
    for term, entry in ABBREVIATIONS.items():
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text):
            lines.append(f"{term} means {entry['meaning']} ({entry['source']}).")
    return "\n".join(lines)


def _get_schedule(context: ToolContext, _arguments: NoInput) -> ScheduleAnswer:
    profile = confirmed_profile(context)
    today = date.today()
    schedule = build_schedule(profile, load_plan(context.db, context.patient_id, profile), today)
    # `chosen` marks a time the patient picked themselves, as opposed to the papers' words.
    answer = ScheduleAnswer(**schedule.model_dump(include=set(ScheduleAnswer.model_fields)))
    return answer.model_copy(update={"summary": schedule_summary(answer, today)})


GET_SCHEDULE = Tool(
    name="get_schedule",
    description=(
        "The patient's own schedule: medicines by time of day and follow-up visits, built by code "
        "from the confirmed papers and the patient's reminder choices. `summary` says it in plain "
        "sentences; cite it as [S1] ('Your schedule has ...'). Times with chosen=true were picked "
        "by the patient; how_often is always the papers' own words. Use this for questions about "
        "what to take today or at a time of day, and about reminders."
    ),
    input_model=NoInput,
    handler=_get_schedule,
)


# --- search_patient_document ---


class Passage(BaseModel):
    id: str  # such as "D1"; the answer cites this ID
    page: int
    section: str
    text: str
    original_document: bool = False


class DocumentSearch(Protocol):
    """What the retriever must offer. It must filter by patient_id itself, in code."""

    def search(self, patient_id: str, query: str, limit: int) -> list[Passage]: ...


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        min_length=1, max_length=300, description="What to look for, using the medicine's name"
    )


class Passages(BaseModel):
    passages: list[Passage]


def _search_patient_document(context: ToolContext, arguments: SearchInput) -> Passages:
    if context.search is None:
        raise ToolError("Searching the papers is not available.")
    # The patient comes from the context, so the model cannot ask for anyone else's papers.
    found = context.search.search(context.patient_id, arguments.query, MAX_PASSAGES)
    return Passages(passages=found[:MAX_PASSAGES])


SEARCH_PATIENT_DOCUMENT = Tool(
    name="search_patient_document",
    description=(
        "Search the patient's own confirmed discharge papers and return up to 4 passages with an "
        "ID (such as D1), the page and the section. Cite the ID. If nothing relevant comes back, "
        "the answer is that it is not in their papers."
    ),
    input_model=SearchInput,
    handler=_search_patient_document,
)
