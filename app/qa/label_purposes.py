""" "What is each of my medicines for?": the papers first, then the drug label in plain words.

ADR-0069 extends ADR-0048 from one medicine to the whole list:
- The patient's papers win: a reason written in the medicine list is quoted word for word.
- Otherwise the FDA label's "indications and usage" is shown in its own words. A copied fragment
  and matching condition words cannot establish a paraphrase's meaning. Only an unchanged complete
  label purpose can pass the phrase check; all other proposals use the original-label fallback.
- The reply says plainly that the label is general information and cannot tell which use is the
  patient's own: the app never guesses the patient's condition.
Code writes everything around the phrases, chooses what is cited and decides what is shown.
"""

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.extraction.quote_check import normalize_for_matching
from app.qa.excerpts import DISEASE_TYPE, unsupported_terms
from app.qa.label_purpose import label_excerpt
from app.qa.validators import _check_advice, _check_diagnosis
from app.safety.messages import NO_CARE_TEAM_LINE
from app.safety.rules import Tier

MAX_USE_WORDS = 35  # the prompt asks for 25; the model often runs over when a label has two uses
MIN_LABEL_WORDS = 3  # a quote shorter than this proves nothing
_LABEL_ID = re.compile(r"L\d{1,6}")
_PAPER_ID = re.compile(r"D\d{1,6}")
_NOT_ALLOWED = re.compile(r"\d|[\[\]*\"“”\n]|\b(?:you|your|yours|yourself)\b", re.IGNORECASE)
_MARKUP = re.compile(r"[\[\]*]")
# "type 2 diabetes" is a name, not an amount; shared with Ask's last gate (excerpts.py).
_DISEASE_TYPE = DISEASE_TYPE


class PlainUse(BaseModel):
    """One label rewritten by the model. Code checks every field before using it."""

    source_id: str = Field(max_length=12)
    use: str = Field(max_length=400)
    label_words: str = Field(max_length=600)


class PlainUses(BaseModel):
    uses: list[PlainUse] = Field(default_factory=list, max_length=20)


@dataclass(frozen=True)
class LabelFound:
    source_id: str  # the label's ID for this question, such as "L1"
    purpose: str  # the label's "indications and usage" text


@dataclass(frozen=True)
class PurposeRow:
    """One confirmed medicine and what the reply may say about it."""

    name: str
    status: str
    paper_id: str | None = None  # the original row supporting the reason or status
    paper_quote: str | None = None
    label: LabelFound | None = None
    plain_use: str | None = None  # unchanged label text only; otherwise use the original fallback


def explainer_message(labels: list[tuple[LabelFound, str]]) -> str:
    """The model's input: each label's ID, the medicine and its purpose text. Nothing else about
    the patient is sent (CLAUDE.md section 13: only what the task needs)."""
    parts = [
        f"[{label.source_id}] {medicine}\n{' '.join(label.purpose.split())}"
        for label, medicine in labels
    ]
    return "Labels:\n\n" + "\n\n".join(parts)


def checked_use(use: str, label_words: str, label_purpose: str) -> str | None:
    """Keep only the complete original purpose, allowing whitespace and case differences.

    Word overlap cannot rule out reversed negation, direction or stronger benefit claims.
    Matching the entire text also prevents dropping a qualification from a longer statement.
    """
    phrase = " ".join(use.split())
    original = " ".join(label_purpose.split())
    if phrase.casefold() != original.casefold():
        return None
    quote = normalize_for_matching(label_words)
    if len(quote.split()) < MIN_LABEL_WORDS or quote not in normalize_for_matching(label_purpose):
        return None  # the model's evidence is not really in the label
    named_types = {m.casefold() for m in _DISEASE_TYPE.findall(label_purpose)}
    without_types = _DISEASE_TYPE.sub(
        lambda m: "" if m.group(0).casefold() in named_types else m.group(0), phrase
    )
    if not phrase or len(phrase.split()) > MAX_USE_WORDS or _NOT_ALLOWED.search(without_types):
        return None
    if unsupported_terms(phrase, label_purpose):
        return None  # an illness or body part this label never mentions
    if _check_advice([phrase]) or _check_diagnosis([phrase]):
        return None
    return original


def plain_uses(answer: PlainUses, labels: dict[str, LabelFound]) -> dict[str, str]:
    """Label ID -> a checked phrase. Unknown IDs and phrases that fail a check are dropped."""
    checked: dict[str, str] = {}
    for item in answer.uses:
        label = labels.get(item.source_id.strip("[] "))
        if label is None or label.source_id in checked:
            continue
        phrase = checked_use(item.use, item.label_words, label.purpose)
        if phrase is not None:
            checked[label.source_id] = phrase
    return checked


def answer_purposes(
    rows: list[PurposeRow], tier: Tier, lead: str = NO_CARE_TEAM_LINE
) -> tuple[str, list[str]]:
    """The reply and the source IDs it cites, one line per medicine."""
    lines = [lead] if tier == Tier.CARE_TEAM else []
    lines.append("Here is what each of your medicines is for:")
    items: list[str] = []
    cited: list[str] = []
    used_label = False
    for row in rows:
        name = _MARKUP.sub("", row.name)
        if row.status in ("STOPPED", "PAUSED"):
            if row.paper_quote and row.paper_id and _PAPER_ID.fullmatch(row.paper_id):
                action = "stop taking it" if row.status == "STOPPED" else "pause it for now"
                items.append(f"- **{name}**: your papers say to {action}. [{row.paper_id}]")
                cited.append(row.paper_id)
            else:
                items.append(
                    f"- **{name}**: I couldn't verify this medicine's status in your original "
                    "papers. Please check your papers or contact your care team."
                )
        elif row.paper_quote and row.paper_id:
            items.append(f"- **{name}**: your papers say “{row.paper_quote}” [{row.paper_id}]")
            cited.append(row.paper_id)
        elif row.label is not None and _LABEL_ID.fullmatch(row.label.source_id):
            used_label = True
            cited.append(row.label.source_id)
            # Recheck at the display boundary as well as when the model's response is parsed.
            verified = (
                checked_use(row.plain_use, row.label.purpose, row.label.purpose)
                if row.plain_use
                else None
            )
            items.append(
                f"- **{name}**: the FDA drug label says, in its own words: "
                f"“{label_excerpt(verified or row.label.purpose)}” [{row.label.source_id}]"
            )
        else:
            items.append(
                f"- **{name}**: I couldn't find general information about it. "
                "Your pharmacist can tell you what it is for."
            )
    lines.append("\n".join(items))
    if used_label:
        lines.append(
            "General information comes from each medicine's FDA drug label. A label lists all "
            "of a medicine's uses and can't tell which one is yours, and your papers don't say. "
            "Your care team or pharmacist can tell you why you take each one."
        )
    return "\n\n".join(lines), cited
