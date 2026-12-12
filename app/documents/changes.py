"""Patient-visible edit history, in plain words (ADR-0075).

What the patient enters is taken as the truth: an edited item is used everywhere, with its new
values, and labelled as the patient's own change beside the papers' original wording. Only a
profile whose edit history is missing still stops answers, because nothing can be trusted there.
"""

import json
import re
from datetime import date

from sqlmodel import Session, select

from app.extraction.quote_check import (
    FUZZY_MIN_SHARE,
    normalize_for_matching,
    share_of_quote_found,
)
from app.models import DocumentPage, ProfileChange, ProfileStatus, ProfileVersion, RetrievalState

CHECK_DOCUMENTS = "Please check your documents or call your healthcare provider."
# Added under an Ask answer while an edit is unreviewed (ADR-0066). Fixed words, no patient text.
EDITED_ITEMS_NOTE = (
    "You changed some details from your papers. Those changed details are not used in this "
    "answer. Open Summary to review them."
)
# Fields the patient sees by these names; any other field is shown with its own words.
FIELD_WORDS = {
    "name_as_written": "name",
    "other_names": "other names",
    "dose": "dose",
    "frequency": "how often",
    "timing": "when to take it",
    "status": "status",
    "as_needed": "only when needed",
    "change_note": "what changed",
    "end_date": "last day",
    "what": "visit",
    "when": "when",
    "with_whom": "with whom",
    "phone": "phone number",
    "hours": "hours",
    "text": "wording",
    "tier": "urgency",
}
# Where a value came from, not something the patient chose: never listed as a change, and never
# treated as the papers being contradicted.
SOURCE_FIELDS = frozenset({"source_quote", "source_page"})
# A before-value shorter than this ("1", "PO") would hide too much unrelated paper text.
MIN_MARKER_CHARS = 4


def original_excerpt(original: str, before: dict) -> str:
    """Locate an exact, bounded source quote or medicine line; never paste a whole page."""
    flat = " ".join(original.split())
    quote = " ".join(str(before.get("source_quote") or "").split())
    name = before.get("name_as_written") or before.get("what") or before.get("name")
    if quote and len(quote) <= 600 and quote in flat:
        start = flat.index(quote)
        if name:
            # The dose can precede the extraction quote in a table. Keep the nearby original
            # medicine name/dose so a correction can be compared, without copying the page.
            first = str(name).split()[0]
            nearby = list(
                re.finditer(
                    r"(?<!\w)" + re.escape(first) + r"(?!\w)",
                    flat[max(0, start - 220) : start],
                    re.I,
                )
            )
            if nearby:
                candidate = max(0, start - 220) + nearby[-1].start()
                end = start + len(quote)
                if "Sig:" not in quote:
                    for line in original.splitlines():
                        sig = " ".join(line.split())
                        if "Sig:" not in sig:
                            continue
                        at = flat.find(sig, end, end + 220)
                        if at >= 0:
                            end = at + len(sig)
                            break
                if end - candidate <= 600:
                    return flat[candidate:end]
        return quote
    if name:
        pattern = re.compile(r"(?<!\w)" + re.escape(str(name)) + r"(?!\w)", re.I)
        for line in original.splitlines():
            if pattern.search(line) and len(line.strip()) <= 600:
                return line.strip()
    return "Relevant original wording could not be located. Please check this page in your PDF."


# Stored as code words ("NOT_STATED", "CALL_CARE_TEAM"); shown as "not stated".
CODE_WORD_FIELDS = frozenset({"status", "tier"})


def _shown(value: object, key: str = "") -> str:
    """A stored value in everyday words: a date as "Wednesday, December 17, 2026"."""
    if value is None or value == "" or value == []:
        return "nothing"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(str(part) for part in value)
    text = str(value)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            day = date.fromisoformat(text)
        except ValueError:
            return text
        return f"{day:%A}, {day:%B} {day.day}, {day.year}"
    return text.replace("_", " ").lower() if key in CODE_WORD_FIELDS else text


def _identity(section: str, before: dict) -> str:
    return str(
        before.get("name_as_written")
        or before.get("what")
        or before.get("name")
        or before.get("text")
        or section
    )


def _plain_change(
    section: str, before: dict, after: dict | None, original: str, page: int | None
) -> str:
    """One change as the patient reads it: what they did, then what their papers say."""
    name = _identity(section, before)
    if after is None:
        sentences = [f"You removed {name}."]
    else:
        sentences = []
        for key in sorted((set(before) | set(after)) - SOURCE_FIELDS):
            old, new = before.get(key), after.get(key)
            if old == new:
                continue
            label = FIELD_WORDS.get(key, key.replace("_", " "))
            if old in (None, "", []):
                sentences.append(f"{name}: you added the {label}, {_shown(new, key)}.")
            else:
                # "As AfterCare read it": the old value is the extraction's reading, which can be
                # wrong; the papers' own words follow, so the patient can compare.
                sentences.append(
                    f"{name}: you changed the {label} from {_shown(old, key)} (as AfterCare "
                    f"read it) to {_shown(new, key)}."
                )
        if not sentences:
            sentences = [f"{name}: you changed it."]
    if original and page:
        excerpt = original_excerpt(original, before)
        if not excerpt.startswith("Relevant original wording could not be located"):
            sentences.append(f"Your papers say: “{excerpt}” (page {page}).")
    return " ".join(sentences)


def contradicts_papers(before: dict, after: dict) -> bool:
    """True when the patient replaced something the papers stated, not just filled in a gap."""
    return any(
        before.get(key) not in (None, "", []) and before.get(key) != after.get(key)
        for key in set(before) - SOURCE_FIELDS
    )


def change_notices(db: Session, version: ProfileVersion) -> tuple[list[str], set[str]]:
    changes = db.exec(
        select(ProfileChange)
        .where(
            ProfileChange.patient_id == version.patient_id,
            ProfileChange.profile_version_id == version.id,
        )
        .order_by(ProfileChange.created_at, ProfileChange.id)
    ).all()
    state = db.get(RetrievalState, version.id)
    if not changes:
        if version.status == ProfileStatus.CONFIRMED and (
            state is None or not state.include_document_text
        ):
            return (
                [
                    "Earlier edits or removals may be present, but their original edit history "
                    "is unavailable. The saved profile cannot be treated as original-document "
                    f"evidence. {CHECK_DOCUMENTS}"
                ],
                set(),
            )
        return [], set()
    pages = {
        page.number: page.text
        for page in db.exec(
            select(DocumentPage).where(
                DocumentPage.patient_id == version.patient_id,
                DocumentPage.document_id == version.document_id,
            )
        ).all()
    }
    notices = []
    for change in changes:
        before = json.loads(change.before_data)
        after = json.loads(change.after_data) if change.after_data is not None else None
        number = before.get("source_page")
        original = pages.get(number, "")
        notices.append(_plain_change(change.section, before, after, original, number))
    return notices, {change.item_id for change in changes}


def edited_item_markers(db: Session, version: ProfileVersion) -> list[str]:
    """Words that identify, in the original papers, what the patient removed or contradicted.

    Any original passage holding one of them stays out of search (ADR-0066, narrowed by
    ADR-0075): a removed item wherever it is named, and an edited item only where the papers
    state the value the patient replaced. A gap the patient filled in (a last day the papers did
    not give) hides nothing, so that medicine's own lines stay searchable.
    """
    markers: set[str] = set()
    for change in db.exec(
        select(ProfileChange).where(
            ProfileChange.patient_id == version.patient_id,
            ProfileChange.profile_version_id == version.id,
        )
    ).all():
        before = json.loads(change.before_data)
        after = json.loads(change.after_data) if change.after_data is not None else None
        if after is None:
            if before.get("source_quote"):
                markers.add(str(before["source_quote"]))
            for key in ("name_as_written", "what", "name", "text"):
                if before.get(key):
                    markers.add(str(before[key]))
            markers.update(str(name) for name in before.get("other_names") or [])
            if change.section == "medicines" and before.get("name_as_written"):
                # Papers often shorten "metoprolol succinate ER" to "metoprolol".
                markers.add(str(before["name_as_written"]).split()[0])
            continue
        if not contradicts_papers(before, after):
            continue
        if before.get("source_quote"):
            markers.add(str(before["source_quote"]))
        for key, value in before.items():
            if key not in SOURCE_FIELDS and after.get(key) != value and isinstance(value, str):
                markers.add(value)
    return sorted(m for m in (" ".join(m.split()) for m in markers) if len(m) >= MIN_MARKER_CHARS)


# A marker this long is a quoted passage: the quote check accepted it with small differences,
# so hiding it must accept the same differences ("3,000 mg" against "3000 mg").
FUZZY_MARKER_CHARS = 20


def mentions_any(text: str, markers: list[str]) -> bool:
    flat = normalize_for_matching(text)
    for marker in markers:
        wanted = normalize_for_matching(marker)
        if not wanted:
            continue
        if re.search(r"(?<!\w)" + re.escape(wanted) + r"(?!\w)", flat):
            return True
        long_quote = len(wanted) >= FUZZY_MARKER_CHARS
        if long_quote and share_of_quote_found(flat, wanted) >= FUZZY_MIN_SHARE:
            return True
    return False
