"""What the router or the planner understood a message to ask (ADR-0070).

A small, fast model reads every question for its meaning: "what r my pills for" and "why do I
take all these?" ask the same thing as "What is each of my medicines for?". It reports that
reading here, and the agent answers with it. Code only checks the reading against the patient's
confirmed papers: a medicine the model names must be one of theirs and must appear in the
message or in the conversation the model was shown, so the model can never pick a medicine from
what it is usually used for.
"""

import re
from typing import Any, Literal

from app.memory.session import Recall
from app.qa.references import named_medicines
from app.summary.profile import ConfirmedProfile

Ask = Literal["LIST", "NEW", "STOPPED", "PURPOSE", "OTHER"]
ASKS: tuple[Ask, ...] = ("LIST", "NEW", "STOPPED", "PURPOSE", "OTHER")
RECENT_TURNS = 4  # how much of the conversation the router and the planner read

ASK_DESCRIPTION = (
    "What the message asks, judged by its meaning, not its wording. LIST: which medicines the "
    "patient takes, or a list of them. NEW: which of their medicines are new. PURPOSE: what one, "
    "some or all of their medicines are for, or why they take them. OTHER: anything else."
)
UNCLEAR_DESCRIPTION = (
    "True only when the message is about one particular medicine but you cannot tell which one "
    "from the medicines and the recent conversation."
)


def all_fields_required(schema: dict[str, Any], _model: type) -> None:
    """List every field as required in the schema sent to the model, so it always gives its
    reading. Python defaults stay, so code and tests may still leave a field out."""
    schema["required"] = list(schema.get("properties", {}))


def profile_medicine(profile: ConfirmedProfile, name: str | None) -> str | None:
    """The profile's own name for a medicine the model wrote, or None if it is not one of theirs.

    Models often copy a whole line of the medicine list ("acetaminophen, Tylenol"), so each piece
    is tried; pieces that point to two different medicines mean no single medicine.
    """
    if not name:
        return None
    found = set()
    for piece in (name, *re.split(r"[,;/()]|\band\b|\bor\b", name)):
        wanted = piece.strip().casefold()
        if not wanted:
            continue
        for medicine in profile.medicines:
            if wanted in (n.casefold() for n in (medicine.name_as_written, *medicine.other_names)):
                found.add(medicine.name_as_written)
    return found.pop() if len(found) == 1 else None


def grounded_focus(
    profile: ConfirmedProfile,
    name: str | None,
    question: str,
    recall: Recall,
    whole_message: str | None = None,
) -> tuple[str | None, bool]:
    """The medicine the model said a message is about, checked by code.

    Returns (focus, guessed). `focus` is the profile's own name, or None. `guessed` is True when
    the message does not name the model's medicine and the conversation does not settle it: the
    model then chose it from what it knows about medicines, or picked one of several, so the
    caller asks which one is meant. `whole_message` is the patient's full message when
    `question` is one part of it: "it" in one part may mean a medicine another part names.
    """
    if not name:
        return None, False  # the model read the message as not about one medicine
    named = named_medicines(profile, question)
    if named:
        # A message that names its medicines says which one it means; two names mean no single
        # focus, whatever the model wrote.
        return (named[0], False) if len(named) == 1 else (None, False)
    medicine = profile_medicine(profile, name)
    if medicine is None:
        return None, True  # not one of the patient's confirmed medicines
    # "It" means the medicine of the latest turn that mentions one, and only if that turn
    # mentions just one: after "furosemide and metoprolol", "it" could be either, so even a
    # model that picks one of them is guessing.
    if whole_message:
        mentioned = set(named_medicines(profile, whole_message))
        if mentioned:
            return (medicine, False) if mentioned == {medicine} else (None, True)
    for turn in reversed(recall.turns[-RECENT_TURNS:]):
        mentioned = set(
            named_medicines(profile, turn.question)
            or ([turn.focus_medicine] if turn.focus_medicine else [])
            or named_medicines(profile, turn.answer)
        )
        if mentioned:
            return (medicine, False) if mentioned == {medicine} else (None, True)
    return None, True


def merged_ask(asks: list[Ask]) -> Ask:
    """One reading for parts that code joins into one: the same ask, else PURPOSE if any part
    asks it (so the purpose rules still apply), else OTHER."""
    if len(set(asks)) == 1:
        return asks[0]
    return "PURPOSE" if "PURPOSE" in asks else "OTHER"
