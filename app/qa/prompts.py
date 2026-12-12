import re

from app.config import PROMPTS_DIR, Settings

PLACEHOLDERS = ("patient_profile", "retrieved_sources", "user_question")
_PLACEHOLDER = re.compile(r"\{(" + "|".join(PLACEHOLDERS) + r")\}")
_VERSION = re.compile(r"v\d+")


def load_answer_prompt(version: str, agent: str = "answer") -> str:
    """An agent's prompt template for one version, such as "v7". Prompts are files, never code.

    `agent` picks the file: "answer" (the medication agent), "summary" or "schedule" (ADR-0063),
    or "diet" (ADR-0073).
    """
    if not _VERSION.fullmatch(version):
        raise ValueError("A prompt version looks like v7")
    if agent not in ("answer", "summary", "schedule", "diet"):
        raise ValueError("Unknown agent prompt")
    text = (PROMPTS_DIR / f"{agent}_agent_system_prompt_{version}.txt").read_text(encoding="utf-8")
    missing = [name for name in PLACEHOLDERS if "{" + name + "}" not in text]
    if missing:
        raise ValueError(f"The prompt is missing its placeholders: {', '.join(missing)}")
    return text


def diet_agent_on(settings: Settings) -> bool:
    """The diet agent is a specialist agent: it runs only with the others (ADR-0073)."""
    return settings.diet_agent and settings.specialist_agents


def router_prompt_file(settings: Settings) -> str:
    """The router's prompt file. With the diet agent on, the version that knows the DIET route."""
    version = (
        settings.diet_router_prompt_version
        if diet_agent_on(settings)
        else settings.router_prompt_version
    )
    if not _VERSION.fullmatch(version):
        raise ValueError("A prompt version looks like v7")
    return f"router_system_prompt_{version}.txt"


def specialist_templates(settings: Settings) -> dict[str, str]:
    """The summary and schedule agents' prompts, loaded only when those agents are on, the diet
    agent's when it is on too, and the orchestrator's planner prompt when it can run (ADR-0063,
    ADR-0065, ADR-0073)."""
    if not settings.specialist_agents:
        return {}
    templates = {
        "summary_template": load_answer_prompt(settings.summary_prompt_version, "summary"),
        "schedule_template": load_answer_prompt(settings.schedule_prompt_version, "schedule"),
    }
    if diet_agent_on(settings):
        templates["diet_template"] = load_answer_prompt(settings.diet_agent_prompt_version, "diet")
    if settings.orchestrator:
        version = (
            settings.diet_planner_prompt_version
            if diet_agent_on(settings)
            else settings.planner_prompt_version
        )
        if not _VERSION.fullmatch(version):
            raise ValueError("A prompt version looks like v7")
        templates["planner_prompt"] = (
            PROMPTS_DIR / f"planner_system_prompt_{version}.txt"
        ).read_text(encoding="utf-8")
    return templates


def label_explainer_prompt(settings: Settings) -> str:
    """The prompt that rewrites drug-label purposes into plain words (ADR-0069), or "" when that
    reply is off: then "What is each of my medicines for?" keeps the medicine-list path."""
    if not (settings.label_purposes and settings.fda_label_lookup):
        return ""
    version = settings.label_explainer_prompt_version
    if not _VERSION.fullmatch(version):
        raise ValueError("A prompt version looks like v7")
    path = PROMPTS_DIR / f"label_purpose_explainer_system_prompt_{version}.txt"
    return path.read_text(encoding="utf-8")


def fill_prompt(
    template: str, *, patient_profile: str, retrieved_sources: str, user_question: str
) -> str:
    """Put the patient's profile, the sources and the question into the template.

    One pass, so a placeholder written inside the patient's own words is not filled in again,
    and braces in their text are left alone (which `str.format` would not do).
    """
    values = {
        "patient_profile": patient_profile,
        "retrieved_sources": retrieved_sources,
        "user_question": user_question,
    }
    return _PLACEHOLDER.sub(lambda match: values[match.group(1)], template)
