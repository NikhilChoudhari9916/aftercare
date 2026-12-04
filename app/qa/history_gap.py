"""Do not turn an in-hospital medicine event into today's treatment instruction.

This deliberately recognises only a historical stop plus an explicitly closed discharge list.
It is not a general contradiction detector and never maps brands using outside knowledge.
"""

import re
from dataclasses import dataclass

from app.extraction.injection_scan import PATTERNS
from app.qa.care_lead import care_team_lead
from app.qa.excerpts import Evidence
from app.summary.profile import ConfirmedProfile
from app.tools.profile_tools import Passage
from app.tools.registry import ToolContext

STOPPED = re.compile(r"\b([a-z][a-z-]{3,})\s+(?:was\s+)?(?:discontinued|stopped)\b", re.I)
DECISION = re.compile(r"\b(?:supposed|should|need|taking|take|stopped)\b", re.I)
CLOSED_LIST = re.compile(r"\bno other (?:medicines|medications) are listed\b", re.I)


@dataclass(frozen=True)
class HistoryGap:
    medicine: str
    history: Passage
    discharge_list: Passage

    def answer(self, profile: ConfirmedProfile) -> str:
        return (
            f"{care_team_lead(profile)}\n\n"
            f"The hospital course says {self.medicine} was discontinued. [{self.history.id}]\n\n"
            f"{self.medicine} is not listed in the discharge-medication section. "
            f"[{self.discharge_list.id}]\n\n"
            "Please ask your care team to clarify your current instructions. "
            "I cannot decide whether you should take or stop this medicine."
        )

    def evidence(self) -> list[Evidence]:
        return [
            Evidence(id=p.id, page=p.page, text=p.text) for p in (self.history, self.discharge_list)
        ]


def find_history_gap(question: str, context: ToolContext) -> HistoryGap | None:
    if context.db is None or not DECISION.search(question):
        return None
    read = getattr(context.search, "verified_passages", None)
    if read is None:
        return None
    passages = [
        p
        for p in read(context.patient_id)
        if p.original_document and not any(pattern.search(p.text) for pattern in PATTERNS.values())
    ]
    histories = [p for p in passages if p.section.casefold() == "hospital course"]
    lists = [
        p
        for p in passages
        if p.section.casefold()
        in ("discharge medications", "your medicine list", "medication list")
        and CLOSED_LIST.search(p.text)
    ]
    for history in histories:
        for event in STOPPED.finditer(history.text):
            name = event.group(1)
            sentence = next(
                (
                    part
                    for part in re.split(r"(?<=[.!?])\s+", history.text)
                    if event.group() in part
                ),
                "",
            )
            if re.search(
                r"\b(?:no|not|never|unclear|uncertain|if|might|may|possible)\b", sentence, re.I
            ):
                continue
            if name.casefold() in {"medicine", "medication", "drug", "treatment", "therapy"}:
                continue
            named = re.compile(rf"\b{re.escape(name)}\b", re.I)
            if not named.search(question):
                continue
            for discharge in lists:
                if not named.search(discharge.text):
                    return HistoryGap(name, history, discharge)
    return None
