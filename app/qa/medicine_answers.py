"""Fixed answers for the common medicine-list questions, backed by complete original table entries.

Which of these a question asks is the router's or the planner's reading of it (ADR-0070); the
code here only writes and checks the reply from the original rows.
"""

from typing import Literal

from app.qa.label_purpose import entry_for
from app.qa.references import named_medicines
from app.safety.messages import NO_CARE_TEAM_LINE
from app.safety.rules import Tier
from app.summary.profile import ConfirmedProfile
from app.tools.paper_medicines import MedicineEntries, MedicineEntry

MedicineQuestion = Literal["new", "stopped", "purposes", "list"]
# The reading of a question (`ask`) and the list reply it asks for.
LIST_INTENTS: dict[str, MedicineQuestion] = {
    "LIST": "list",
    "NEW": "new",
    "STOPPED": "stopped",
    "PURPOSE": "purposes",
}
STOPPED_STATUSES = ("STOPPED", "PAUSED")


def asked_entries(
    entries: MedicineEntries, profile: ConfirmedProfile, question: str
) -> MedicineEntries:
    """The rows a list question is about: those of the medicines it names ("what are furosemide
    and lisinopril for?"), else every row. A named medicine with no row keeps every row, so
    nothing the patient asked about is left out."""
    wanted = named_medicines(profile, question)
    if not wanted:
        return entries
    rows = [entry_for(entries.passages, profile, name) for name in wanted]
    if any(row is None for row in rows):
        return entries
    return MedicineEntries(passages=[row for row in entries.passages if row in rows])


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
    elif intent == "stopped":
        selected = selected_entries(entries, intent)
        if not selected:
            return "\n\n".join(
                [
                    *lines,
                    "I couldn't verify any entry in your medicine list that says to stop or "
                    "hold a medicine.",
                ]
            )
        lines.append("Your papers say to stop or hold these medicines. Their own words:")
        lines += [f"- **{e.name}**: “{e.text}” [{e.id}]" for e in selected]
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
    if intent == "stopped":
        return [e for e in entries.passages if e.status in STOPPED_STATUSES]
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
