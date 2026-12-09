"""Fixed reply texts written by code, shared by the question graph and the orchestrator's merge."""

from app.qa.care_lead import care_team_lead
from app.qa.validators import fallback_message
from app.safety.rules import Tier
from app.summary.profile import ConfirmedProfile

SCHEDULE_REPLY = (
    "Your reminder times are on your Schedule page. You can also download a calendar file there."
)
OUT_OF_SCOPE_REPLY = (
    "I can help explain your confirmed uploaded discharge papers. "
    "That question is outside this scope."
)


def fallback_reply(profile: ConfirmedProfile, tier: Tier) -> str:
    """The safe fallback. A Tier 2 patient is also told, first, who on their care team to call."""
    text = fallback_message(profile)
    if tier != Tier.CARE_TEAM:
        return text
    return f"{care_team_lead(profile)} {text}"
