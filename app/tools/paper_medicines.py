"""Read complete medicine-list entries from original text; never infer a medical purpose."""

import re
from collections import Counter

from pydantic import BaseModel
from sqlmodel import select

from app.documents.changes import edited_item_markers, mentions_any
from app.models import DocumentPage, ProfileVersion
from app.summary.original_medicines import original_instructions
from app.summary.profile import load_confirmed_profile
from app.tools.profile_tools import Passage
from app.tools.registry import NoInput, Tool, ToolContext, ToolError

HEADING = re.compile(r"(?im)^\s*(?:your medicine list|discharge medications|medication list)\s*$")
STATUS = re.compile(
    r"(?im)(?<!\w)(NEW|STOPPED|PAUSED|CONTINUE(?:D)?(?::[^\n]*)?|CHANGED:[^\n]*)[ \t]*$"
)


TABLE_SECTION = "Original medicine-list entry"  # a complete row of the papers' table
# Only the medicine's own line (no table to verify): enough for Ask's list, never shown as the
# complete original instruction (ADR-0072) or used as a verified row for a status (ADR-0071).
LINE_SECTION = "Medicine line from the papers"


class MedicineEntry(Passage):
    name: str
    status: str | None
    purpose_quote: str | None


class MedicineEntries(BaseModel):
    passages: list[MedicineEntry]


def medicine_entries(context: ToolContext, _arguments: NoInput) -> MedicineEntries:
    if context.db is None:
        raise ToolError("Original medicine-list entries are unavailable.")
    profile = load_confirmed_profile(context.db, context.patient_id)
    # An edited medicine has no anchor, so the count check below refuses a partial list.
    if profile is None or profile.review_blocks_answers:
        raise ToolError("Please review your original papers before using the medicine list.")
    version = context.db.get(ProfileVersion, profile.version_id)
    pages = context.db.exec(
        select(DocumentPage)
        .where(
            DocumentPage.patient_id == context.patient_id,
            DocumentPage.document_id == version.document_id,
        )
        .order_by(DocumentPage.number)
    ).all()
    markers = edited_item_markers(context.db, version)
    first_words = Counter(m.name_as_written.split()[0].casefold() for m in profile.medicines)
    entries = []
    status_count = 0
    for page in pages:
        heading = HEADING.search(page.text)
        if heading is None:
            continue
        body = page.text[heading.end() :]
        status_count += len(list(STATUS.finditer(body)))
        anchors = []
        for medicine in profile.medicines:
            if medicine.source_page != page.number:
                continue
            candidates = [medicine.name_as_written, *medicine.other_names]
            first = medicine.name_as_written.split()[0]
            if first_words[first.casefold()] == 1:
                candidates.append(first)
            matches = []
            for name in candidates:
                # Anchoring to the beginning of a physical row prevents matching mentions in
                # another medicine's instructions. The entire entry is retained as evidence.
                pattern = r"(?im)^\s*\(?" + r"\s+".join(map(re.escape, name.split()))
                match = re.search(pattern + r"(?![\w-])", body)
                if match:
                    matches.append(match)
            if matches:
                match = min(matches, key=lambda m: (m.start(), -len(m.group())))
                anchors.append((match.start(), " ".join(match.group().strip().lstrip("(").split())))
        anchors.sort()
        for i, (start, name) in enumerate(anchors):
            end = anchors[i + 1][0] if i + 1 < len(anchors) else len(body)
            row = body[start:end].strip()
            if i + 1 == len(anchors):
                # End the last table row before a following section, not after a marker in
                # the right-hand column: NEW may share a line with a name/instruction.
                boundary = re.search(
                    r"\n[ \t]*\n|(?im:^[ \t]*(?:Pain relief|Follow-up|Food|Activity|"
                    r"When to call)[: ])",
                    row,
                )
                if boundary:
                    row = row[: boundary.start()].strip()
            status = STATUS.search(row)
            if status is None:
                continue  # unknown layout: use the regular question path; do not guess a row
            if mentions_any(row, markers):
                # A row holding a detail the patient edited or removed (ADR-0066) must not
                # bring it back as evidence; a partial list is refused below like any other.
                continue
            flat = " ".join(row.split())
            # The whole row is the purpose quote, keeping dose limits and warnings, rather than
            # cutting away a negation or qualification around a purpose phrase.
            purpose = _purpose(flat)
            entries.append(
                MedicineEntry(
                    id=f"D{2000 + len(entries) + 1}",
                    name=name,
                    page=page.number,
                    section=TABLE_SECTION,
                    text=flat,
                    original_document=True,
                    status=status.group(1).split(":")[0].upper(),
                    purpose_quote=purpose,
                )
            )
    if status_count == 0:
        # Papers without a recognised medicine-list table (bullets, "D/C meds", no status
        # column): each confirmed medicine's own line, word for word from its page, is its entry.
        # Where status rows exist, the strict count above still catches a missed medicine.
        complete = original_instructions(context.db, version)
        by_name = {
            medicine.name_as_written: complete[key]
            for key, medicine in zip(profile.medicine_ids, profile.medicines, strict=True)
            if key in complete
        }
        entries = _entries_from_source_lines(profile.medicines, pages, markers, by_name)
        status_count = len(entries)
    # Partial coverage is not enough to answer "each" or enumerate all new medicines.
    if len(entries) != len(profile.medicines) or len(entries) != status_count or not entries:
        raise ToolError("The complete original medicine list could not be verified.")
    return MedicineEntries(passages=entries)


# A status only when the line itself says it; otherwise none is claimed.
LINE_STATUS = (
    ("PAUSED", re.compile(r"\b(?:hold|held|pause[d]?)\b", re.I)),
    ("STOPPED", re.compile(r"\b(?:stop|stopped|discontinue[d]?)\b", re.I)),
    ("NEW", re.compile(r"\b(?:new|start)\b", re.I)),
)


def _entries_from_source_lines(medicines, pages, markers, complete=None) -> list[MedicineEntry]:
    flat_pages = {page.number: " ".join(page.text.split()) for page in pages}
    raw_pages = {page.number: page.text for page in pages}
    entries = []
    for medicine in medicines:
        # Prefer a complete bounded instruction over a clipped extraction quote. The shared
        # reader has already checked the original document, edits and injection boundaries.
        quote = (complete or {}).get(medicine.name_as_written) or medicine.source_quote or ""
        quote = " ".join(quote.split())
        page_text = flat_pages.get(medicine.source_page, "")
        start = page_text.casefold().find(quote.casefold()) if quote else -1
        if start >= 0:
            row = page_text[start : start + len(quote)]
        else:
            # An edited item's quote is withheld from tools; its page still has the papers'
            # own line, the one that starts with its name.
            row = _line_starting_with(raw_pages.get(medicine.source_page, ""), medicine)
            if row is None:
                continue  # not found word for word: the count check refuses the list
        if mentions_any(row, markers):
            continue  # an edited or removed detail is never brought back as evidence
        status = next((name for name, words in LINE_STATUS if words.search(row)), None)
        entries.append(
            MedicineEntry(
                id=f"D{2000 + len(entries) + 1}",
                name=medicine.name_as_written,
                page=medicine.source_page,
                section=LINE_SECTION,
                text=row,
                original_document=True,
                status=status,
                purpose_quote=_purpose(row),
            )
        )
    return entries


def _line_starting_with(page_text: str, medicine) -> str | None:
    names = [medicine.name_as_written, *getattr(medicine, "other_names", [])]
    for segment in re.split(r"[\n•]", page_text):
        line = " ".join(segment.split())
        for name in names:
            pattern = r"\(?" + r"\s+".join(map(re.escape, name.split())) + r"(?![\w-])"
            if name and re.match(pattern, line, re.I):
                return line
    return None


def _purpose(flat: str) -> str | None:
    for sentence in re.split(r"(?<=[.!?])\s+", flat):
        if re.search(r"\b(?:as needed|is used|is prescribed) for\b", sentence, re.I):
            if not re.search(r"\b(?:not|never|avoid|don't|don’t)\b", sentence, re.I):
                return flat
            break
    return None


def medicine_table_entries(context: ToolContext, arguments: NoInput) -> MedicineEntries:
    """Complete table rows only, for screens that show a row as the full original instruction."""
    entries = medicine_entries(context, arguments)
    if any(entry.section != TABLE_SECTION for entry in entries.passages):
        raise ToolError("The papers have no verified medicine table.")
    return entries


READ_ORIGINAL_MEDICINE_ENTRIES = Tool(
    name="read_original_medicine_entries",
    description=(
        "Read complete medicine-list rows from this patient's unchanged original "
        "uploaded document, including explicit status markers and literal purpose phrases. "
        "No external sources, edits or inferred purposes are used."
    ),
    input_model=NoInput,
    handler=medicine_entries,
)
