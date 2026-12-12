"""Which medicine courses are over, and which give a length but no last day (ADR-0054).

Plain code, no model. "Today" is always passed in, so the result is the same in a test as in use.
Nothing here guesses a date: a length such as "4 more days" is never turned into a last day,
because the papers' start point (the discharge day, the first dose) is not always stated.
"""

import re
from datetime import date
from typing import Literal

from app.extraction.schema import ExtractedMedication, MedStatus

CourseState = Literal["ended", "needs_last_day"]

_NUMBER = r"\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fourteen"
# A length of time the patient is to keep taking the medicine: "for 3 days", "4 more days",
# "for the next 2 weeks", "a 7-day course", "x 5 days". A "30 day supply" is not a course length.
_LENGTH = re.compile(
    rf"\b(?:for|x|next|another)\s+(?:the\s+next\s+)?(?:{_NUMBER})\s+(?:more\s+)?(?:days?|weeks?)\b"
    rf"|\b(?:{_NUMBER})\s+more\s+(?:days?|weeks?)\b"
    rf"|\b(?:{_NUMBER})[\s-](?:days?|weeks?)\s+course\b",
    re.IGNORECASE,
)


def parse_last_day(text: str | None) -> date | None:
    """The last day as a date, or None if the papers gave none or it is not a valid date."""
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def _words(medicine: ExtractedMedication) -> str:
    parts = (medicine.frequency, medicine.timing, medicine.change_note, medicine.source_quote)
    return " ".join(part for part in parts if part)


def _is_active(medicine: ExtractedMedication) -> bool:
    return medicine.status not in (MedStatus.STOPPED, MedStatus.PAUSED)


def _is_scheduled(medicine: ExtractedMedication) -> bool:
    """Taken on a schedule, so a missing last day matters to the calendar."""
    return _is_active(medicine) and not (
        medicine.as_needed or medicine.status == MedStatus.AS_NEEDED
    )


def has_length_without_last_day(medicine: ExtractedMedication) -> bool:
    """The papers give a length ("for 3 days") but no last day was found or entered."""
    return (
        _is_scheduled(medicine)
        and parse_last_day(medicine.end_date) is None
        and bool(_LENGTH.search(_words(medicine)))
    )


_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fourteen": 14,
}  # fmt: skip


def course_days(medicine: ExtractedMedication) -> int | None:
    """How many days a course with no last day lasts, as the papers write it ("x 5 more days"
    is 5, "for 2 weeks" is 14), or None if there is no such course or the papers give more
    than one length. The patient's first day at home turns this into a last day (ADR-0078);
    code never guesses that first day."""
    if not has_length_without_last_day(medicine):
        return None
    lengths = {_days(match.group(0)) for match in _LENGTH.finditer(_words(medicine))} - {None}
    return lengths.pop() if len(lengths) == 1 else None


def _days(text: str) -> int | None:
    match = re.search(rf"({_NUMBER})[\s-]+(?:more\s+)?(days?|weeks?)", text, re.IGNORECASE)
    if match is None:
        return None
    raw = match.group(1).lower()
    number = int(raw) if raw.isdigit() else _WORD_NUMBERS.get(raw)
    if not number:
        return None
    return number * (7 if match.group(2).lower().startswith("week") else 1)


def course_ended(medicine: ExtractedMedication, today: date) -> bool:
    """The papers' last day is before today."""
    last_day = parse_last_day(medicine.end_date)
    return _is_active(medicine) and last_day is not None and last_day < today


def course_state(medicine: ExtractedMedication, today: date) -> CourseState | None:
    if course_ended(medicine, today):
        return "ended"
    if has_length_without_last_day(medicine):
        return "needs_last_day"
    return None
