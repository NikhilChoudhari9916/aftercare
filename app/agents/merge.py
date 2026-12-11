"""Joining the orchestrator's part answers (ADR-0065, design items 8-12).

Every part was already checked on its own. This code only puts the checked texts together: it
writes no new claim. It keeps the care-team line once and first, shows each fixed line once, turns
several failed parts into one safe fallback line at the end, and stops a reply that grew too long.
"""

from dataclasses import dataclass

from app.agents.replies import LABEL_NOTE, OUT_OF_SCOPE_REPLY, SCHEDULE_REPLY, fallback_reply
from app.qa.care_lead import care_team_lead
from app.qa.excerpts import Evidence
from app.safety.messages import TIER1_MESSAGE
from app.safety.rules import Tier
from app.summary.profile import ConfirmedProfile

FIXED_LINES = (SCHEDULE_REPLY, OUT_OF_SCOPE_REPLY, LABEL_NOTE)


@dataclass(frozen=True)
class PartResult:
    route: str
    outcome: str
    reply: str
    cited: list[str]
    evidence: list[Evidence]
    failed_checks: list[str]
    tool_names: list[str]
    focus_medicine: str | None
    # False for a code-written reply (the list from the original rows, the label's own words, a
    # verified excerpt): only the model's words count towards the merged word limit.
    model_written: bool = True
    # This part's own word limit, when it asked about several medicines (ADR-0070).
    max_words: int | None = None


@dataclass(frozen=True)
class Merged:
    reply: str
    outcome: str
    cited: list[str]
    evidence: list[Evidence]
    failed_checks: list[str]
    tool_names: list[str]
    focus_medicine: str | None


def _without_lead(reply: str, lead: str) -> tuple[str, bool]:
    if reply.startswith(lead):
        return reply[len(lead) :].strip(), True
    return reply.strip(), False


def merge_parts(
    parts: list[PartResult], *, profile: ConfirmedProfile, tier: Tier, max_words: int
) -> Merged:
    failed_checks = [check for p in parts for check in p.failed_checks]
    tool_names = [name for p in parts for name in p.tool_names]
    fallback = fallback_reply(profile, tier)

    if any(p.outcome == "emergency" for p in parts):
        return Merged(TIER1_MESSAGE, "emergency", [], [], failed_checks, tool_names, None)

    lead = care_team_lead(profile)
    needs_lead = tier == Tier.CARE_TEAM
    paragraphs: list[str] = []
    fixed_seen: list[str] = []
    any_fallback = False
    model_words = 0
    for p in parts:
        if p.outcome == "fallback":
            any_fallback = True
            continue
        body, had_lead = _without_lead(p.reply, lead)
        needs_lead = needs_lead or had_lead
        for paragraph in body.split("\n\n"):
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            if paragraph in FIXED_LINES:
                if paragraph not in fixed_seen:
                    fixed_seen.append(paragraph)
            else:
                paragraphs.append(paragraph)
                if p.model_written:
                    model_words += len(paragraph.split())

    answered = [p for p in parts if p.outcome == "answered"]
    if model_words > sum(p.max_words or max_words for p in parts):
        return Merged(
            fallback, "fallback", [], [], [*failed_checks, "MERGED_TOO_LONG"], tool_names, None
        )

    if answered:
        outcome = "answered"
    elif parts and all(p.outcome == "out_of_scope" for p in parts):
        outcome = "out_of_scope"
    elif any(p.outcome == "redirect" for p in parts) and not any_fallback:
        outcome = "redirect"
    else:
        outcome = "fallback"

    pieces = [*([lead] if needs_lead and paragraphs else []), *paragraphs, *fixed_seen]
    if any_fallback:
        # For a Tier 2 patient the fallback line starts with the care team; say that only once.
        pieces.append(_without_lead(fallback, lead)[0] if lead in pieces else fallback)
    reply = "\n\n".join(pieces)

    cited = list(dict.fromkeys(cid for p in parts for cid in p.cited))
    evidence = list({e.id: e for p in parts for e in p.evidence}.values())
    focus = next((p.focus_medicine for p in answered if p.focus_medicine), None)
    return Merged(reply, outcome, cited, evidence, failed_checks, tool_names, focus)
