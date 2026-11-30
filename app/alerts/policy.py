"""When a question is serious enough to alert an aide, and when it is not (ADR-0060).

Plain code. The rule that matters most: a tier the safety gate fell back to because its own
classifier failed is **not** a reason to email anyone. Only an emergency, a keyword-rule Tier 2,
or a Tier 2 that at least one classifier run really gave counts.
"""

from app.safety.gate import GateResult
from app.safety.rules import Tier

ALERT_EMERGENCY = 1
ALERT_CARE_TEAM = 2


def alert_tier(outcome: str, tier: int, gate: GateResult | None) -> int | None:
    """1 for a possible emergency, 2 for needing the care team soon, None for no alert."""
    if outcome == "emergency":
        return ALERT_EMERGENCY
    if tier != Tier.CARE_TEAM or gate is None:
        return None
    if gate.rule_hits:
        return ALERT_CARE_TEAM
    # A run that failed is counted as Tier 2 by the gate, so take those away before counting.
    real_tier2_runs = sum(run == Tier.CARE_TEAM for run in gate.classifier_runs)
    real_tier2_runs -= gate.classifier_failures
    return ALERT_CARE_TEAM if real_tier2_runs > 0 else None
