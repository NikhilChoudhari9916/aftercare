"""The plain-language summary. Built from the confirmed profile by plain code, no model (ADR-0040).

Every sentence says what "your papers" say and carries the page it came from, so the screen can
show a "From your papers, page N" tag. Nothing here says whether the patient has a condition,
and nothing tells anyone to start, stop, skip or change a medicine: it repeats the papers.
"""

import re
from datetime import date, datetime

from pydantic import BaseModel

from app.extraction.missed_lines import MissedLine
from app.extraction.schema import ExtractedMedication, MedStatus
from app.summary.courses import CourseState, course_state, parse_last_day
from app.summary.original_warnings import CALL_911_CUE
from app.summary.profile import ConfirmedProfile
from app.summary.schedule import follow_up_line, is_as_needed

INTRO = (
    "This is what your discharge papers say, in plain words. "
    "If anything looks wrong, call your care team or your pharmacist."
)


class SummaryLine(BaseModel):
    text: str
    source_page: int | None = None


class SummarySection(BaseModel):
    key: str
    title: str
    lines: list[SummaryLine]


class SummaryMedicine(BaseModel):
    """One medicine for its own card on the Summary screen. The papers' words, not advice."""

    name: str
    other_names: list[str]
    dose: str | None
    how_often: str  # the frequency and timing words as the papers write them
    status: str  # NEW, CHANGED, CONTINUED, STOPPED, PAUSED, AS_NEEDED or NOT_STATED
    as_needed: bool
    note: str | None  # the papers' own words about a change, or the line for a stopped medicine
    end_date: str | None
    # "ended" (the last day has passed) or "needs_last_day" (a length but no last day), else None
    course: CourseState | None = None
    source_page: int | None
    instruction_quote: str | None = None  # complete verified original row, attached by the API


class PaperMedicinePurpose(BaseModel):
    name: str
    quote: str | None
    page: int


class AbbreviationNote(BaseModel):
    term: str
    meaning: str
    source: str
    url: str
    page: int
    quote: str


class Summary(BaseModel):
    version: int
    intro: str
    sections: list[SummarySection]
    medicines: list[SummaryMedicine] = []
    medicine_purposes: list[PaperMedicinePurpose] = []
    abbreviation_notes: list[AbbreviationNote] = []
    confirmed_at: datetime | None = None  # when the patient confirmed this profile
    possible_missed_lines: list[MissedLine] = []  # lines with a dose that were not extracted


def _plain(text: str) -> str:
    """Drop a trailing full stop so the sentence we build around it ends with just one."""
    return text.strip().rstrip(".")


def _name(medicine: ExtractedMedication) -> str:
    others = [name for name in medicine.other_names if name]
    return (
        f"{medicine.name_as_written} (also called {', '.join(others)})"
        if others
        else (medicine.name_as_written)
    )


def _distinct_timing(medicine: ExtractedMedication) -> str | None:
    timing = medicine.timing
    if timing and timing.casefold() in (medicine.frequency or "").casefold():
        return None
    return timing


def _urgent_source_only(warning) -> bool:
    return bool(re.search(r"\b(?:self[ -]harm|suicid\w*)\b", warning.text, re.I)) or (
        warning.tier == "CALL_911"
        and not CALL_911_CUE.match(" ".join(warning.source_quote.split()))
    )


def _weight_instruction(text: str) -> bool:
    return bool(
        re.match(
            r"\s*(?:weigh\s+(?:yourself|your body)|(?:record|log|check)\s+(?:your\s+)?"
            r"(?:daily\s+)?weight)\b",
            text,
            re.I,
        )
    )


def _urgent_words(warning) -> str:
    quote = warning.source_quote.strip()
    if not quote:
        return "The original urgent instruction could not be verified. Please check your papers."
    # Keep the actual destination in the paper (for example a crisis line), rather than
    # inventing a care-team destination from the extraction schema's two tier labels.
    match = (
        re.search(r"Contact crisis line[^.]*[.]?", quote, re.I)
        if re.search(r"self[ -]harm|suicid", warning.text, re.I)
        else None
    )
    return "Your papers say: " + (match.group() if match else quote)


def _how(medicine: ExtractedMedication) -> str:
    parts = [
        f"listed strength {medicine.dose}" if medicine.dose else None,
        medicine.frequency,
        _distinct_timing(medicine),
    ]
    return ", ".join(part for part in parts if part)


STOPPED_NOTE = "Your papers say to stop this medicine. Ask your pharmacist if you are not sure."
ASK_BEFORE_RESTARTING = "Ask your care team or your pharmacist before you start it again."


def _paused_note(medicine: ExtractedMedication) -> str:
    """ "On hold:" and the papers' own words. The app never says when to restart (ADR-0049)."""
    words = (medicine.change_note or "").strip().rstrip(".")
    lead = f"On hold: {words}." if words else "Your papers say to pause this medicine."
    return f"{lead} {ASK_BEFORE_RESTARTING}"


def _medicine_card(medicine: ExtractedMedication, today: date | None) -> SummaryMedicine:
    if medicine.status == MedStatus.STOPPED:
        note = STOPPED_NOTE
    elif medicine.status == MedStatus.PAUSED:
        note = _paused_note(medicine)
    else:
        note = medicine.change_note if medicine.status == MedStatus.CHANGED else None
    return SummaryMedicine(
        name=medicine.name_as_written,
        other_names=[name for name in medicine.other_names if name],
        dose=medicine.dose,
        how_often=" ".join(
            part for part in (medicine.frequency, _distinct_timing(medicine)) if part
        ),
        status=medicine.status.value,
        as_needed=is_as_needed(medicine),
        note=note,
        end_date=medicine.end_date,
        course=course_state(medicine, today) if today else None,
        source_page=medicine.source_page,
    )


def _medicine_sentence(medicine: ExtractedMedication) -> str:
    name, how = _name(medicine), _how(medicine)
    if medicine.status == MedStatus.STOPPED:
        return f"Your papers say to stop {name}. Ask your pharmacist if you are not sure."
    if medicine.status == MedStatus.PAUSED:
        return f"Your papers say to pause {name}. {_paused_note(medicine)}"
    if is_as_needed(medicine):
        base = f"Your papers list {name} to take only when needed"
        return f"{base}: {how}." if how else f"{base}."
    if medicine.status == MedStatus.CHANGED:
        base = f"Your papers say {name} has changed"
        sentence = f"{base}. Now: {how}." if how else f"{base}."
        return f"{sentence} {medicine.change_note}" if medicine.change_note else sentence
    verb = {MedStatus.NEW: "list a new medicine", MedStatus.CONTINUED: "say to continue"}.get(
        medicine.status
    )
    if verb is None:
        return f"Your papers list {name}: {how}." if how else f"Your papers list {name}."
    text = f"Your papers {verb}: {name}"
    return f"{text}, {how}." if how else f"{text}."


def _with_course(sentence: str, medicine: ExtractedMedication, today: date | None) -> str:
    """Add what code knows about the course: it is over, or its last day is missing."""
    state = course_state(medicine, today) if today else None
    if state == "ended":
        last_day = parse_last_day(medicine.end_date)
        shown = f"{last_day:%B} {last_day.day}, {last_day.year}" if last_day else "an earlier day"
        return f"{sentence} Your papers give {shown} as the last day, and that day has passed."
    if state == "needs_last_day":
        return f"{sentence} Your papers give a length of time but no last day."
    return sentence


def build_summary(profile: ConfirmedProfile, today: date | None = None) -> Summary:
    sections: list[SummarySection] = []

    def add(key: str, title: str, lines: list[SummaryLine]) -> None:
        if key in ("urgent_original", "call_911"):
            lines = list({(line.source_page, line.text): line for line in lines}.values())
        if lines:
            sections.append(SummarySection(key=key, title=title, lines=lines))

    add(
        "document_changes",
        "Changes need checking",
        [SummaryLine(text=notice) for notice in profile.review_notices],
    )
    add(
        "medicines",
        "Your medicines",
        [
            SummaryLine(
                text=_with_course(_medicine_sentence(m), m, today), source_page=m.source_page
            )
            for m in profile.medicines
        ],
    )
    add(
        "allergies",
        "Allergies in your papers",
        [
            SummaryLine(text=f"Your papers say: {_plain(a.text)}.", source_page=a.source_page)
            for a in profile.allergies
        ],
    )
    add(
        "alerts",
        "Special notes in your papers",
        [
            SummaryLine(text=f"Your papers say: {_plain(a.text)}.", source_page=a.source_page)
            for a in profile.alerts
        ],
    )
    add(
        "follow_ups",
        "Visits and tests",
        [
            SummaryLine(
                text=f"{f.what}: {f.when}" + (f", with {f.with_whom}." if f.with_whom else "."),
                source_page=f.source_page,
            )
            for f in profile.follow_ups
        ],
    )
    add(
        "visit_dates_need_checking",
        "Check the appointment date",
        [
            SummaryLine(text=line.review_note, source_page=line.source_page)
            for f in profile.follow_ups
            if (line := follow_up_line(f, discharge_date=profile.discharge_date)).review_note
        ],
    )
    add(
        "pending_results",
        "Tests still waiting for results",
        [
            SummaryLine(
                text=f"Not back yet: {_plain(r.what)}."
                + (f" Your papers say: {_plain(r.who_follows_up)}." if r.who_follows_up else ""),
                source_page=r.source_page,
            )
            for r in profile.pending_results
        ],
    )
    add(
        "call_911",
        "Call 911 right away",
        [
            SummaryLine(
                text=f"Your papers say to call 911 for: {_plain(w.text)}.",
                source_page=w.source_page,
            )
            for w in profile.warning_signs
            if w.tier == "CALL_911" and not _urgent_source_only(w)
        ],
    )
    add(
        "call_care_team",
        "Call your care team",
        [
            SummaryLine(
                text=f"Your papers say to call your care team for: {_plain(w.text)}.",
                source_page=w.source_page,
            )
            for w in profile.warning_signs
            if w.tier == "CALL_CARE_TEAM" and not _urgent_source_only(w)
        ],
    )
    add(
        "urgent_original",
        "Urgent instructions from your papers",
        [
            SummaryLine(text=_urgent_words(w), source_page=w.source_page)
            for w in profile.warning_signs
            if _urgent_source_only(w)
        ],
    )
    add(
        "diet",
        "Food and drink",
        [
            SummaryLine(text=f"Your papers say: {_plain(d.text)}.", source_page=d.source_page)
            for d in profile.diet_limits
            if not _weight_instruction(d.text)
        ],
    )
    add(
        "home_care",
        "Other care instructions",
        [
            SummaryLine(text=f"Your papers say: {_plain(d.text)}.", source_page=d.source_page)
            for d in profile.diet_limits
            if _weight_instruction(d.text)
        ],
    )
    add(
        "care_team",
        "Who to call",
        [
            SummaryLine(
                text=f"{c.name}: {c.phone}" + (f" ({c.hours})." if c.hours else "."),
                source_page=c.source_page,
            )
            for c in profile.care_team
        ],
    )
    # Last and calm: the patient's own changes, which are used everywhere (ADR-0075).
    add("your_changes", "Your changes", [SummaryLine(text=note) for note in profile.edit_notes])
    return Summary(
        version=profile.version,
        intro=INTRO,
        sections=sections,
        medicines=[_medicine_card(m, today) for m in profile.medicines],
        confirmed_at=profile.confirmed_at,
        possible_missed_lines=profile.possible_missed_lines,
    )
