"""Read complete instructions for display, independently of medicine-status inference.

Only bounded medicine sections in the current owner's document are eligible. These quotes
do not change the profile, establish a status or infer a purpose.
"""

import json
import re
from collections import Counter

from sqlmodel import Session, select

from app.documents.changes import edited_item_markers, mentions_any
from app.extraction.injection_scan import PATTERNS
from app.extraction.schema import ExtractedMedication
from app.models import DocumentPage, ProfileChange, ProfileItem, ProfileVersion

HEADING = re.compile(
    r"(?im)^[ \t]*(?:your medicine list|discharge medications|medication list|"
    r"medicines at discharge|d/c meds)[ \t]*$"
)
END = re.compile(
    r"(?im)^[ \t]*(?:Pain relief:|Instructions\b|Diet\b|Precautions\b|Follow[- ]?up\b|"
    r"When to call\b|Activity\b|Contacts\b|SYNTHETIC SAMPLE\b)"
)


def instruction_rows(text: str, medicines: dict[str, ExtractedMedication]) -> dict[str, str]:
    """Recognise table rows, bullet entries or complete medicine-action sentences.

    Every entry starts at its own medicine name, never a mention inside another instruction.
    All extracted medicines delimit rows, including removed ones (filtered by the caller).
    """
    heading = HEADING.search(text)
    if not heading:
        return {}
    end = END.search(text, heading.end())
    if end is None:
        return {}
    body = text[heading.end() : end.start()]
    firsts = Counter(m.name_as_written.split()[0].casefold() for m in medicines.values())
    anchors = []
    for key, medicine in medicines.items():
        names = [medicine.name_as_written, *medicine.other_names]
        first = medicine.name_as_written.split()[0]
        if firsts[first.casefold()] == 1:
            names.append(first)
        matches = []
        for name in names:
            name_re = r"\s+".join(map(re.escape, name.split())) + r"(?![\w-])"
            # Prose starts with an explicit action, at the start of a sentence. Bullet/table
            # names start a physical row. A mention after 'while taking' cannot be an anchor.
            pattern = (
                r"(?im)(?:^[ \t]*(?:[•\-][ \t]*)?|"
                r"(?<=[.!?])[ \t\n]+(?:Take|Start|Continue|Stop)[ \t\n]+|"
                r"^[ \t]*(?:Take|Start|Continue|Stop)[ \t]+)(?:" + name_re + r")"
            )
            matches.extend(re.finditer(pattern, body))
        if matches:
            match = min(matches, key=lambda m: (m.start(), -len(m.group())))
            anchors.append((match.start(), key))
    anchors.sort()
    if len({a[0] for a in anchors}) != len(anchors):
        return {}
    result = {}
    for index, (start, key) in enumerate(anchors):
        stop = anchors[index + 1][0] if index + 1 < len(anchors) else len(body)
        row = body[start:stop].strip().lstrip("• ")
        # Lists often end with a status recap or 'No other medicines'. Neither is part of
        # the final medicine's instructions. Blank lines delimit bullet/last-table entries.
        row = re.split(r"\n[ \t]*\n|\n[ \t]*•", row, maxsplit=1)[0].strip()
        # An unextracted medicine still ends the current prose instruction.
        next_action = re.search(r"(?<=[.!?])\s+(?:Take|Start|Continue|Stop)\s+", row)
        if next_action:
            row = row[: next_action.start()].strip()
        statuses = re.findall(
            r"(?im)(?<!\w)(?:NEW|STOPPED|PAUSED|CONTINUE(?:D)?(?::[^\n]*)?|CHANGED:[^\n]*)[ \t]*$",
            row,
        )
        if len(statuses) > 1:
            continue  # unknown/missing table rows cannot be attributed to their neighbour
        row = re.split(
            r"(?im)^.*\b(?:are new medicines|is unchanged|no other medicines are listed)\b", row
        )[0].strip()
        if row and len(row) <= 1800 and not any(p.search(row) for p in PATTERNS.values()):
            result[key] = " ".join(row.split())
    return result


def original_instructions(db: Session, version: ProfileVersion) -> dict[str, str]:
    """Quotes keyed by current medicine item ID, scoped to this version and document."""
    items = db.exec(
        select(ProfileItem).where(
            ProfileItem.patient_id == version.patient_id,
            ProfileItem.profile_version_id == version.id,
            ProfileItem.section == "medicines",
        )
    ).all()
    originals = {item.id: json.loads(item.data) for item in items}
    changed = set()
    for change in db.exec(
        select(ProfileChange)
        .where(
            ProfileChange.patient_id == version.patient_id,
            ProfileChange.profile_version_id == version.id,
            ProfileChange.section == "medicines",
        )
        .order_by(ProfileChange.created_at, ProfileChange.id)
    ).all():
        if change.item_id not in changed:
            originals[change.item_id] = json.loads(change.before_data)
            changed.add(change.item_id)
    medicines = {}
    for key, data in originals.items():
        try:
            medicines[key] = ExtractedMedication.model_validate(data)
        except ValueError:
            continue
    markers = edited_item_markers(db, version)
    result = {}
    for page in db.exec(
        select(DocumentPage).where(
            DocumentPage.patient_id == version.patient_id,
            DocumentPage.document_id == version.document_id,
        )
    ).all():
        rows = instruction_rows(
            page.text, {k: m for k, m in medicines.items() if m.source_page == page.number}
        )
        for key, row in rows.items():
            if key not in changed and not mentions_any(row, markers):
                result[key] = row
    return result
