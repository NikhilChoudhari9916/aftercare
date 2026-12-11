"""The orchestrator's plan: what the planner (a small, fast model) proposes, and the code that
decides whether to trust it (ADR-0065, design items 3-4a).

The planner only splits a question. Code keeps the safety promises: a Tier 2 question is never
split, unknown medicines are dropped, and a plan that loses a medicine or a "what is it for"
question is thrown away, so a rewording can never switch a check off.
"""

import logging
import threading
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agents.understanding import (
    ASK_DESCRIPTION,
    UNCLEAR_DESCRIPTION,
    Ask,
    all_fields_required,
    merged_ask,
    profile_medicine,
)
from app.config import Settings
from app.qa.excerpts import PURPOSE
from app.qa.references import named_medicines
from app.qa.text import tokens
from app.safety.rules import Tier
from app.summary.profile import ConfirmedProfile

logger = logging.getLogger(__name__)


class PlanPart(BaseModel):
    model_config = ConfigDict(json_schema_extra=all_fields_required)

    route: Literal["MEDICINE", "SCHEDULE", "SUMMARY", "OUT_OF_SCOPE"]
    question: str
    focus_medicine: str | None = None
    # The planner's reading of this part (ADR-0070); code checks the medicine it names.
    ask: Ask = Field(default="OTHER", description=ASK_DESCRIPTION)
    unclear_medicine: bool = Field(default=False, description=UNCLEAR_DESCRIPTION)


class Plan(BaseModel):
    """What the planner returns. It never answers the patient."""

    parts: list[PlanPart] = Field(min_length=1)


@dataclass(frozen=True)
class CleanPlan:
    parts: list[PlanPart]
    truncated: bool


def orchestrator_on(settings: Settings) -> bool:
    """The orchestrator runs only with the specialist agents it hands parts to (ADR-0063)."""
    return settings.orchestrator and settings.specialist_agents


def warn_if_orchestrator_cannot_run(settings: Settings) -> None:
    """Say at startup when ORCHESTRATOR is on but has no specialists to hand parts to."""
    if settings.orchestrator and not settings.specialist_agents:
        logger.warning(
            "ORCHESTRATOR is on but SPECIALIST_AGENTS is off, so the orchestrator will not run"
        )


def known_medicine(profile: ConfirmedProfile, name: str | None) -> str | None:
    """The profile's own name for a medicine the model named, or None if it is not theirs."""
    return profile_medicine(profile, name)


def _merge_duplicates(parts: list[PlanPart]) -> list[PlanPart]:
    """Parts for the same agent and medicine become one, keeping every part's words and what
    each part asks (ADR-0070)."""
    merged: dict[tuple[str, str | None], PlanPart] = {}
    for p in parts:
        key = (p.route, p.focus_medicine)
        if key in merged:
            first = merged[key]
            merged[key] = first.model_copy(
                update={
                    "question": f"{first.question} {p.question}",
                    "ask": merged_ask([first.ask, p.ask]),
                    "unclear_medicine": first.unclear_medicine or p.unclear_medicine,
                }
            )
        else:
            merged[key] = p
    return list(merged.values())


def clean_plan(
    plan: Plan, *, profile: ConfirmedProfile, question: str, tier: Tier, max_parts: int
) -> CleanPlan | None:
    """The plan code will run, or None to throw it away and use the single router instead."""
    if tier == Tier.CARE_TEAM:
        # A symptom always gets the one care-team answer, in the patient's own words.
        return CleanPlan(parts=[PlanPart(route="MEDICINE", question=question)], truncated=False)

    # The parts, before any are cut, must still ask everything the patient asked: no meaningful
    # word of the question may be missing from all of them (medicine names are checked below).
    every_part = " ".join(p.question for p in plan.parts)
    medicine_words = {
        word
        for medicine in profile.medicines
        for name in (medicine.name_as_written, *medicine.other_names)
        for word in tokens(name)
    }
    if set(tokens(question)) - set(tokens(every_part)) - medicine_words:
        return None

    truncated = len(plan.parts) > max_parts
    parts = [
        p.model_copy(update={"focus_medicine": known_medicine(profile, p.focus_medicine)})
        for p in plan.parts[:max_parts]
    ]
    parts = _merge_duplicates(parts)

    asked = " ".join(p.question for p in parts)
    if PURPOSE.search(question) and not any(PURPOSE.search(p.question) for p in parts):
        return None
    # Every medicine the patient asked "what is it for" about must still be asked that way, or
    # its part would skip the purpose reply and the purpose-passage rule (ADR-0048, ADR-0059).
    for match in PURPOSE.finditer(question):
        for medicine in named_medicines(profile, match.group(0)):
            if not any(
                PURPOSE.search(p.question) and medicine in named_medicines(profile, p.question)
                for p in parts
            ):
                return None
    named = set(named_medicines(profile, question))
    if named != set(named_medicines(profile, asked)):
        # A lost medicine leaves part of the question unanswered; an added one is the planner's
        # guess, which would skip the "which medicine do you mean?" question (CLAUDE.md).
        return None
    return CleanPlan(parts=parts, truncated=truncated)


class ToolBudget:
    """The question's tool calls, shared by every part (CLAUDE.md section 4: at most 6)."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._used = 0
        self._lock = threading.Lock()

    def take(self, n: int) -> bool:
        with self._lock:
            if self._used + n > self._limit:
                return False
            self._used += n
            return True

    def take_up_to(self, n: int) -> int:
        """Take as many of `n` calls as are left, and say how many: a request that would go over
        the limit runs up to it instead of losing the whole answer (ADR-0069)."""
        with self._lock:
            granted = max(0, min(n, self._limit - self._used))
            self._used += granted
            return granted
