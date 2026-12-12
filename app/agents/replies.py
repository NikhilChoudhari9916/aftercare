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

# Added under every answer that cites a drug label's general use (ADR-0070): the label is never
# the patient's own reason, and only their care team can say which use is theirs.
LABEL_NOTE = (
    "General uses come from each medicine's FDA drug label, not from your papers. A label lists "
    "every use of a medicine and can't tell which one is yours. Your care team or pharmacist can "
    "tell you why you take it."
)

# Said when the planner found more parts than one reply answers (ADR-0065): nothing the patient
# asked is dropped without telling them.
PLAN_TRUNCATED_REPLY = (
    "Your message asked more than I can answer at once. Please ask the rest on its own."
)


def fallback_reply(profile: ConfirmedProfile, tier: Tier) -> str:
    """The safe fallback. A Tier 2 patient is also told, first, who on their care team to call."""
    text = fallback_message(profile)
    if tier != Tier.CARE_TEAM:
        return text
    return f"{care_team_lead(profile)} {text}"
