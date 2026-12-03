"""The follow-up buttons under an answer, chosen by code from the fixed list (SAFE_FOLLOWUPS).

The model is never asked which buttons to show: its <followups> block is ignored, so a button
can only ever be one of these fixed questions. A button about one medicine says "this medicine"
or "it", which the reference rule turns into the medicine from the last answer when it is tapped.
"""

from app.qa.grounding import SAFE_FOLLOWUPS
from app.safety.rules import Tier

MAX_BUTTONS = 3

CARE_TEAM = ("When should I call 911 instead?", "What follow-up visits are listed?")
ONE_MEDICINE = (
    "What dose is listed for this medicine?",
    "When do my papers say to take it?",
    "What other names does this medicine have?",
)
GENERAL = ("What changed?", "Which medicine was stopped?", "What follow-up visits are listed?")


def choose_followups(question: str, *, tier: Tier, focus_medicine: str | None) -> list[str]:
    if tier == Tier.CARE_TEAM:
        options = CARE_TEAM
    elif focus_medicine:
        options = ONE_MEDICINE
    else:
        options = GENERAL
    asked = question.strip().casefold()
    return [q for q in options if q in SAFE_FOLLOWUPS and q.casefold() != asked][:MAX_BUTTONS]
