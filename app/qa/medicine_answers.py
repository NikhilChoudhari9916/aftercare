"""Fixed answers for two common list questions, backed by complete original table entries."""

import re
from typing import Literal

from app.safety.messages import NO_CARE_TEAM_LINE
from app.safety.rules import Tier
from app.tools.paper_medicines import MedicineEntries, MedicineEntry

MedicineQuestion = Literal["new", "purposes", "list"]


def medicine_question(question: str) -> MedicineQuestion | None:
    text = " ".join(question.casefold().strip(' \t\r\n?‘’“”"').split())
    # A request to repeat the list adds no clinical instruction. Strip only this complete
    # courtesy suffix; dose, symptom and reminder-setting clauses must stay in the question.
    text = re.sub(
        r"(?:[.!?]\s*|\s+)(?:can|could) you (?:please )?remind me(?: please)?[.!?]*$",
        "",
        text,
    )
    if re.fullmatch(
        r"(?:which|what) (?:of )?(?:my |the )?(?:medicine|medication)s? "
        r"(?:is|are|was|were) (?:the )?new",
        text,
    ) or re.fullmatch(r"which (?:is|are) (?:my |the )?new (?:medicine|medication)s?", text):
        return "new"
    if re.fullmatch(
        r"what (?:is|are) (?:each of |all of )?(?:my |the |these )?"
        r"(?:medicine|medication)s? (?:used )?for",
        text,
    ):
        return "purposes"
    if re.fullmatch(
        r"(?:what|which) (?:medicine|medication|pill)s? (?:am i|do i) (?:taking|take|on)"
        r"|what (?:is|are) (?:all )?(?:of )?(?:my|the) (?:medicine|medication|med|pill)s?"
        r"|(?:list|show|tell me) (?:me )?(?:all )?(?:of )?(?:my|the) "
        r"(?:medicine|medication|med|pill)s?",
        text,
    ):
        return "list"
    return None


def answer_medicine_list(
    entries: MedicineEntries, intent: MedicineQuestion, tier: Tier, lead: str = NO_CARE_TEAM_LINE
) -> str:
    lines = []
    if tier == Tier.CARE_TEAM:
        lines.append(lead)
    if intent == "new":
        selected = [e for e in entries.passages if e.status == "NEW"]
        if not selected:
            return "\n\n".join(
                [
                    *lines,
                    "I couldn't verify any entries explicitly marked NEW in your medicine list.",
                ]
            )
        lines.append("Your uploaded medicine list explicitly marks these medicines NEW:")
        lines += [f"- **{e.name}** — marked **NEW**. [{e.id}]" for e in selected]
    elif intent == "list":
        lines.append("Your uploaded medicine list includes these medicines:")
        for entry in entries.passages:
            marked = f" — marked **{entry.status}**" if entry.status else ""
            lines.append(f"- **{entry.name}**{marked}. [{entry.id}]")
    else:
        lines.append("Here is what I can verify in the medicine-list entries:")
        for entry in entries.passages:
            status = " (marked STOPPED)" if entry.status == "STOPPED" else ""
            purpose = (
                f"Original words: “{entry.purpose_quote}”"
                if entry.purpose_quote
                else "I couldn't verify a purpose in this medicine-list entry."
            )
            lines.append(f"- **{entry.name}**{status}: {purpose} [{entry.id}]")
        lines.append("I won't infer a purpose from a medicine's name or timing.")
    return "\n\n".join(lines)


def selected_entries(entries: MedicineEntries, intent: MedicineQuestion) -> list[MedicineEntry]:
    """The rows a list question asks about: the NEW ones, or every row."""
    if intent == "new":
        return [e for e in entries.passages if e.status == "NEW"]
    return list(entries.passages)


def missing_medicines(entries: MedicineEntries, intent: MedicineQuestion, answer: str) -> list[str]:
    """Medicines the papers' list holds for this question that the answer never names.

    A model-worded list is kept only if this is empty (ADR-0061): leaving a medicine out of "what
    am I taking?" is the one mistake in a list that nobody would notice. The first word of the
    name is enough ("metoprolol" for "metoprolol succinate ER").
    """
    text = answer.casefold()
    return [
        entry.name for entry in selected_entries(entries, intent)
        if entry.name.split()[0].casefold() not in text
    ]  # fmt: skip
