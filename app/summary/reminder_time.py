"""Reading a reminder time from the patient's own words (ADR-0057).

The model only turns a sentence the patient typed into a clock time. It never sees the papers or
the schedule and never chooses a default. Plain code then checks the time against the part of the
day and snaps it to the dropdown's 30-minute steps, and the patient confirms it by tapping Save.
A time the code rejects is simply not used.
"""

import re

from pydantic import BaseModel, Field

from app.config import Settings
from app.llm import LLM, LLMError
from app.prompts import load_prompt
from app.summary.schedule import Slot

STEP_MINUTES = 30

# The times each part of the day's dropdown offers: first and last, inclusive.
SLOT_WINDOWS: dict[Slot, tuple[str, str]] = {
    Slot.MORNING: ("05:00", "11:30"),
    Slot.MIDDAY: ("11:00", "15:00"),
    Slot.EVENING: ("16:00", "20:30"),
    Slot.BEDTIME: ("20:00", "23:30"),
}


class TimeGuess(BaseModel):
    """What the model returns: a 24-hour time such as "07:30", or None if the words give none."""

    time: str | None = Field(description="24-hour HH:MM stated or clearly implied, else null")


def _minutes(hhmm: str) -> int | None:
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", hhmm):
        return None
    try:
        hours, minutes = hhmm.split(":")
        value = int(hours) * 60 + int(minutes)
    except ValueError:
        return None
    return value if 0 <= value < 24 * 60 else None


def snap_to_option(slot: Slot, hhmm: str | None) -> str | None:
    """The nearest 30-minute option for this part of the day, or None if the time does not fit."""
    value = _minutes(hhmm) if hhmm else None
    if value is None:
        return None
    first, last = (_minutes(edge) for edge in SLOT_WINDOWS[slot])
    snapped = (value + STEP_MINUTES // 2) // STEP_MINUTES * STEP_MINUTES  # halfway rounds up
    if not first <= snapped <= last:
        return None
    return f"{snapped // 60:02d}:{snapped % 60:02d}"


def interpret_time(llm: LLM, settings: Settings, slot: Slot, text: str) -> str | None:
    """A dropdown option read from the patient's words, or None. A model problem gives None."""
    version = settings.reminder_time_prompt_version
    system = load_prompt(f"reminder_time_system_prompt_{version}.txt")
    user = (
        f"<part_of_day>{slot.value.lower()}</part_of_day>\n"
        f"<patient_words>\n{_safe(text)}\n</patient_words>"
    )
    try:
        guess = llm.extract(
            model=settings.model_fast,
            system=system,
            user=user,
            schema=TimeGuess,
            max_tokens=settings.reminder_time_max_tokens,
        )
    except LLMError:
        return None
    return snap_to_option(slot, guess.time)


def _safe(text: str) -> str:
    # Angle brackets are swapped so the patient's words cannot close the tag around them.
    return text.replace("<", "＜").replace(">", "＞")
