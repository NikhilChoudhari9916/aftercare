import re

from app.config import PROMPTS_DIR, Settings

PLACEHOLDERS = ("patient_profile", "retrieved_sources", "user_question")
_PLACEHOLDER = re.compile(r"\{(" + "|".join(PLACEHOLDERS) + r")\}")
_VERSION = re.compile(r"v\d+")


def load_answer_prompt(version: str, agent: str = "answer") -> str:
    """An agent's prompt template for one version, such as "v7". Prompts are files, never code.

    `agent` picks the file: "answer" (the medication agent), "summary" or "schedule" (ADR-0063).
    """
    if not _VERSION.fullmatch(version):
        raise ValueError("A prompt version looks like v7")
    if agent not in ("answer", "summary", "schedule"):
        raise ValueError("Unknown agent prompt")
    text = (PROMPTS_DIR / f"{agent}_agent_system_prompt_{version}.txt").read_text(encoding="utf-8")
    missing = [name for name in PLACEHOLDERS if "{" + name + "}" not in text]
    if missing:
        raise ValueError(f"The prompt is missing its placeholders: {', '.join(missing)}")
    return text


def specialist_templates(settings: Settings) -> dict[str, str]:
    """The summary and schedule agents' prompts, loaded only when those agents are on, and the
    orchestrator's planner prompt when it can run too (ADR-0063, ADR-0065)."""
    if not settings.specialist_agents:
        return {}
    templates = {
        "summary_template": load_answer_prompt(settings.summary_prompt_version, "summary"),
        "schedule_template": load_answer_prompt(settings.schedule_prompt_version, "schedule"),
    }
    if settings.orchestrator:
        if not _VERSION.fullmatch(settings.planner_prompt_version):
            raise ValueError("A prompt version looks like v7")
        templates["planner_prompt"] = (
            PROMPTS_DIR / f"planner_system_prompt_{settings.planner_prompt_version}.txt"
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
