"""Which steps answered a question, in plain words, for the patient to see (owner's request).

Built by code from the route the graph reports, never by a model: the safety check always ran;
the planner read the question when the orchestrator was on; then each part's agent, or code
when the reply was written from the papers' own words. An emergency shows no trail: its fixed
911 words stand alone.
"""

AGENT_NAMES = {
    "MEDICINE": "Medication agent",
    "SCHEDULE": "Schedule agent",
    "SUMMARY": "Summary agent",
    "DIET": "Diet agent",
}
# Replies code wrote from the papers' own words, the label's own words or fixed text.
CODE_NAMES = {
    "PAPER_LIST": "Written by code from your papers",
    "PAPER_EXCERPT": "Written by code from your papers",
    "LABEL_PURPOSE": "Written by code from the drug label",
    "LABEL_PURPOSES": "Written by code from the drug label",
    "DIET_LIST": "Written by code from the diet guidance",
    "ABBREVIATION_KEY": "Written by code from your papers",
    "CLARIFY": "Asked which medicine you mean",
}
SAFETY = "Safety check"
PLANNER = "Planner"


def _step(route: str) -> str | None:
    return AGENT_NAMES.get(route) or CODE_NAMES.get(route)


def agent_trail(*, task: str, outcome: str, planned: bool) -> list[str]:
    """The steps, in order. `planned` is whether the planner read the question."""
    if outcome == "emergency":
        return []
    steps = [SAFETY]
    if task.startswith("MULTI:"):
        parts = task.removeprefix("MULTI:").split("+")
        steps.append(f"{PLANNER}: {len(parts)} parts")
        named = [_step(part) for part in parts]
        steps += list(dict.fromkeys(step for step in named if step))
        return steps
    if planned:
        steps.append(PLANNER)
    step = _step(task)
    if step:
        steps.append(step)
    return steps
