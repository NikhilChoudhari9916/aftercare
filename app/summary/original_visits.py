"""Complete, unchanged visit rows from the current patient's original document."""

import json
import re
from dataclasses import dataclass

from sqlmodel import Session, select

from app.documents.changes import edited_item_markers, mentions_any
from app.extraction.injection_scan import PATTERNS
from app.extraction.schema import ExtractedFollowUp
from app.models import DocumentPage, ProfileChange, ProfileItem, ProfileVersion
from app.summary.profile import ConfirmedProfile, load_confirmed_profile
from app.summary.schedule import parse_follow_up_date

TABLE_HEADER = re.compile(r"(?im)^[ \t]*What[ \t]{2,}When[ \t]{2,}Where[^\n]*\n")
TABLE_END = re.compile(
    r"\n[ \t]*\n|(?im:^[ \t]*(?:Tests still pending[^\n]*|Daily weight log|"
    r"Important phone numbers|When to call[^\n]*)[ \t]*$)"
)
MAX_VISIT_CHARS = 2000
MAX_PROSE_VISIT_CHARS = 700
PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")


@dataclass(frozen=True)
class OriginalVisit:
    item_id: str
    what: str
    text: str
    page: int
    display_text: str | None = None
    clarification: str | None = None


def _matches(quote: str, text: str) -> list[re.Match]:
    words = quote.split()
    return list(re.finditer(r"\s+".join(map(re.escape, words)), text)) if words else []


def _table_rows(text: str, items: dict[str, ExtractedFollowUp]) -> dict[str, str]:
    header = TABLE_HEADER.search(text)
    if header is None:
        return {}
    end = TABLE_END.search(text, header.end())
    if end is None:
        return {}  # no reliable boundary: do not include another section or a page footer
    body = text[header.end() : end.start()]
    anchors = []
    for key, item in items.items():
        matches = _matches(item.source_quote, body)
        if len(matches) != 1:
            return {}  # an ambiguous or missing row must not be absorbed into its neighbour
        match = matches[0]
        start = body.rfind("\n", 0, match.start()) + 1
        anchors.append((start, match.end(), key, item))
    anchors.sort(key=lambda row: row[0])
    if len({a[0] for a in anchors}) != len(anchors):
        return {}
    rows = {}
    for index, (start, quote_end, key, item) in enumerate(anchors):
        stop = anchors[index + 1][0] if index + 1 < len(anchors) else len(body)
        if quote_end > stop:
            continue
        raw = body[start:stop].rstrip()
        lines = raw.splitlines()
        indent = len(lines[0]) - len(lines[0].lstrip())
        # Continuations in the first column complete the visit's name (e.g. "function
        # (BMP)"). An extra, unextracted visit in this range fails this equality check.
        first_column = [
            re.split(r"[ \t]{2,}", line.strip(), maxsplit=1)[0]
            for line in lines
            if line.strip() and len(line) - len(line.lstrip()) <= indent + 1
        ]
        if " ".join(first_column).casefold() != " ".join(item.what.split()).casefold():
            continue
        row = raw.strip()
        if row.endswith((".", "!", "?")) and len(row) <= MAX_VISIT_CHARS:
            rows[key] = row
    return rows


def _table_display(raw: str) -> str | None:
    """Join wrapped cells by column, retaining the immutable raw row for evidence checks."""
    lines = raw.splitlines()
    chunks = list(re.finditer(r"\S.*?(?=[ \t]{2,}|$)", lines[0]))
    if len(chunks) != 3:
        return None
    starts = [c.start() for c in chunks]
    columns = [[], [], []]
    for line in lines:
        for chunk in re.finditer(r"\S.*?(?=[ \t]{2,}|$)", line):
            column = min(range(3), key=lambda i: abs(chunk.start() - starts[i]))
            columns[column].append(chunk.group().strip())
    return "\n".join(" ".join(cell) for cell in columns if cell)


def _bullet_visit(text: str, start: int, stop: int) -> str | None:
    bullets = list(re.finditer(r"(?m)^[ \t]*[•-][ \t]+", text))
    for index, bullet in enumerate(bullets):
        end = bullets[index + 1].start() if index + 1 < len(bullets) else len(text)
        boundary = re.search(r"\n[ \t]*\n", text[bullet.end() : end])
        if boundary:
            end = bullet.end() + boundary.start()
        if bullet.end() <= start and stop <= end:
            # Only follow-up sections, never hospital history or incidental bullets.
            before = text[: bullet.start()]
            headings = list(
                re.finditer(
                    r"(?im)^[ \t]*(?:F/U|Followup|Follow-up|Follow-up appointments)[ \t]*$", before
                )
            )
            if headings and not re.search(
                r"(?im)^[ \t]*(?:Contacts|Instructions|Hospital course|Billing)[ \t]*$",
                before[headings[-1].end() :],
            ):
                return text[bullet.end() : end].strip()
    return None


def original_visits(db: Session, patient_id: str, profile: ConfirmedProfile) -> list[OriginalVisit]:
    current = load_confirmed_profile(db, patient_id)
    if current is None or current.version_id != profile.version_id or current.review_blocks_answers:
        return []
    version = db.exec(
        select(ProfileVersion).where(
            ProfileVersion.id == current.version_id, ProfileVersion.patient_id == patient_id
        )
    ).one()
    pages = {
        p.number: p.text
        for p in db.exec(
            select(DocumentPage).where(
                DocumentPage.patient_id == patient_id,
                DocumentPage.document_id == version.document_id,
            )
        ).all()
    }
    originals = {
        i.id: json.loads(i.data)
        for i in db.exec(
            select(ProfileItem).where(
                ProfileItem.patient_id == patient_id,
                ProfileItem.profile_version_id == current.version_id,
                ProfileItem.section == "follow_ups",
            )
        ).all()
    }
    # Removed/edited rows still delimit their neighbours, but can never be returned as facts.
    seen = set()
    for change in db.exec(
        select(ProfileChange)
        .where(
            ProfileChange.patient_id == patient_id,
            ProfileChange.profile_version_id == current.version_id,
            ProfileChange.section == "follow_ups",
        )
        .order_by(ProfileChange.created_at, ProfileChange.id)
    ).all():
        if change.item_id not in seen:
            originals[change.item_id] = json.loads(change.before_data)
            seen.add(change.item_id)
    items = {}
    for key, data in originals.items():
        try:
            items[key] = ExtractedFollowUp.model_validate(data)
        except ValueError:
            continue
    markers = edited_item_markers(db, version)
    result = []
    for page, text in pages.items():
        on_page = {key: item for key, item in items.items() if item.source_page == page}
        table = TABLE_HEADER.search(text) is not None
        rows = _table_rows(text, on_page) if table else {}
        for key in current.follow_up_ids:
            item = on_page.get(key)
            if item is None:
                continue
            quote = rows.get(key)
            if not table:
                matches = _matches(item.source_quote, text)
                if len(matches) == 1:
                    match = matches[0]
                    before = list(PARAGRAPH_BREAK.finditer(text, 0, match.start()))
                    after = PARAGRAPH_BREAK.search(text, match.end())
                    start = before[-1].end() if before else 0
                    stop = after.start() if after else len(text)
                    candidate = text[start:stop].strip()
                    candidate = re.sub(r"(?i)^Follow[- ]?up(?: appointments)?\s*\n", "", candidate)
                    candidate = re.split(r"(?im)^Electronically signed\b", candidate)[0].strip()
                    bullet = _bullet_visit(text, match.start(), match.end())
                    # A clipped table line cannot masquerade as a complete prose instruction.
                    if (
                        candidate.endswith((".", "!", "?"))
                        and len(candidate) <= MAX_PROSE_VISIT_CHARS
                        and not re.search(r"\S[ \t]{2,}\S|\bhospital course\b", candidate, re.I)
                    ):
                        quote = candidate
                    if bullet and len(bullet) <= MAX_PROSE_VISIT_CHARS:
                        quote = bullet
            if (
                quote
                and len(quote) <= MAX_VISIT_CHARS
                and not mentions_any(quote, markers)
                and not any(pattern.search(quote) for pattern in PATTERNS.values())
            ):
                display = _table_display(quote) if table else None
                clarification = None
                flat = " ".join(quote.split())
                if (
                    re.search(r"\bcall\b.*\bschedul", flat, re.I)
                    and re.search(r"\bwithin \d+ (?:days?|wks?|weeks?)\b", flat, re.I)
                    and parse_follow_up_date(flat) is None
                ):
                    clarification = "Your papers give no exact appointment date; call to schedule."
                result.append(OriginalVisit(key, item.what, quote, page, display, clarification))
    return result
