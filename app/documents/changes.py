"""Patient-visible edit history. Extracted values are never called original document facts."""

import json
import re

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
        identity = (
            before.get("name_as_written")
            or before.get("what")
            or before.get("name")
            or before.get("text")
            or change.section
        )
        lines = [f"Edited item (as originally extracted): {identity}"]
        if after is None:
            lines += [
                "Originally extracted item (check against the document): "
                + json.dumps(before, ensure_ascii=False),
                "Your edit: item removed (user-entered change, not document evidence).",
            ]
        else:
            for key in sorted(set(before) | set(after)):
                if before.get(key) == after.get(key):
                    continue
                label = key.replace("_", " ")
                lines += [
                    f"Originally extracted {label} (check against the document): "
                    + json.dumps(before.get(key), ensure_ascii=False),
                    f"Your edited {label}: "
                    + json.dumps(after.get(key), ensure_ascii=False)
                    + " (user-entered, not document evidence).",
                ]
        lines.append(CHECK_DOCUMENTS)
        lines.append(
            f"Original document (page {number}): "
            + (
                original_excerpt(original, before)
                if original
                else "Original text unavailable; no original value verified."
            )
        )
        notices.append("\n\n".join(lines))
    return notices, {change.item_id for change in changes}


def edited_item_markers(db: Session, version: ProfileVersion) -> list[str]:
    """Words that identify an edited or removed item in the original papers (ADR-0066).

    Any original passage holding one of them stays out of search, so neither the disputed
    original value nor the item itself can become answer evidence. Broad on purpose: a passage
    about an unrelated item is lost rather than an edited one kept.
    """
    markers: set[str] = set()
    for change in db.exec(
        select(ProfileChange).where(
            ProfileChange.patient_id == version.patient_id,
            ProfileChange.profile_version_id == version.id,
        )
    ).all():
        before = json.loads(change.before_data)
        after = json.loads(change.after_data) if change.after_data is not None else {}
        if before.get("source_quote"):
            markers.add(str(before["source_quote"]))
        if change.after_data is None or change.section == "medicines":
            # A removed item, or a medicine whose dose may sit next to its name in any row,
            # is hidden wherever it is named. An edited contact or visit is hidden only where
            # its disputed old value appears, so "call the nurse line" passages stay.
            for key in ("name_as_written", "what", "name", "text"):
                if before.get(key):
                    markers.add(str(before[key]))
            markers.update(str(name) for name in before.get("other_names") or [])
        if change.section == "medicines" and before.get("name_as_written"):
            # Papers often shorten "metoprolol succinate ER" to "metoprolol".
            markers.add(str(before["name_as_written"]).split()[0])
        for key, value in before.items():
            if after.get(key) != value and isinstance(value, str):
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
