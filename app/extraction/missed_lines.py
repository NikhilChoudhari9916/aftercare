"""Warn about lines that look like a medicine with a dose but were not extracted (ADR-0051).

Plain code, no model. After extraction, find lines in the papers that mention a dose (a number
and a unit such as mg or mEq) which no extracted item accounts for. The patient is shown them and
asked to look, so a medicine the extraction skipped does not vanish without anyone noticing.

A table row is "accounted for" when it names an extracted medicine (or one of its other names) or
overlaps an extracted item's quote, so the several lines of one row are judged together. In running
text every dose is tied to the words just before it, because one sentence can name two medicines
("Stop meloxicam 15 mg while taking rivaroxaban"). Text under a "hospital course" heading is
skipped: it describes the stay, not what to take at home.

This is a warning, not a verdict. It can only see lines with a number and a unit, and it may flag
a drug that was only given in the hospital. It never adds, removes or changes an item.
"""

import re
from dataclasses import dataclass

import pymupdf
from pydantic import BaseModel

from app.extraction.schema import SOURCED_SECTIONS, ExtractedProfile

MAX_LINES = 10  # more than this is noise, not a warning
EXCERPT_CHARS = 200
MIN_QUOTE_CHARS = 8  # a very short quote would match inside almost any line

# A strength: a number and a unit. Lab values ("110 mg/dL") are not medicine doses.
DOSE = re.compile(
    r"(?<![\w.])\d+(?:[.,]\d+)*\s?(?:mg|mcg|µg|μg|meq|units?|iu|ml|puffs?|drops?)\b"
    r"(?!\s*/\s*(?:dl|l)\b)",
    re.IGNORECASE,
)
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
HOSPITAL_COURSE = re.compile(
    r"hospital course|clinical course|brief course|history of present illness|hpi|"
    r"hospital stay",
    re.IGNORECASE,
)
# Words that often sit right before a number and are not a medicine's name.
NOT_A_NAME = frozenset(
    "than more less over under about each every only with from when then this that your take "
    "takes taking give given start stop hold continue dose doses dosage daily once twice tablet "
    "tablets capsule capsules pill pills puff puffs drop drops total maximum limit also plus "
    "unit units strength oral sodium salt fluid fluids water caffeine alcohol sugar protein".split()
)
LIST_MARKER = re.compile(r"^(?:[•·▪◦\-*–]|\d{1,2}[.)])\s")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")


class MissedLine(BaseModel):
    page: int
    excerpt: str


@dataclass(frozen=True)
class Unit:
    page: int
    text: str
    is_table_row: bool = False


def _squash(text: str) -> str:
    """Lowercase letters and digits only, so spacing and punctuation never decide a match."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _tidy(text: str) -> str:
    return " ".join(text.split())


def _in_any(point: tuple[float, float], rects: list[pymupdf.Rect]) -> bool:
    return any(rect.contains(pymupdf.Point(*point)) for rect in rects)


def _table_rows(page: pymupdf.Page) -> tuple[list[Unit], list[pymupdf.Rect]]:
    rows, rects = [], []
    for table in page.find_tables().tables:
        rects.append(pymupdf.Rect(table.bbox))
        for row in table.rows:
            text = _tidy(page.get_text("text", clip=pymupdf.Rect(row.bbox), sort=True))
            if text:
                rows.append(Unit(page.number + 1, text, is_table_row=True))
    return rows, rects


def _is_heading(block: dict) -> bool:
    """A short, bold, single-line block with no full stop."""
    lines = block["lines"]
    if len(lines) != 1:
        return False
    spans = lines[0]["spans"]
    text = _tidy("".join(span["text"] for span in spans))
    bold = all(span["flags"] & 16 for span in spans if span["text"].strip())
    return bool(text) and len(text) <= 60 and not text.endswith(".") and bold


def _text_units(page: pymupdf.Page, table_rects: list[pymupdf.Rect]) -> list[Unit]:
    """Sentences and list items outside the tables, leaving out the hospital course."""
    pieces: list[str] = []
    skipping = False  # reset on every page, so a missed heading can only add warnings
    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 0:
            continue
        if _is_heading(block):
            heading = _tidy("".join(s["text"] for s in block["lines"][0]["spans"]))
            skipping = bool(HOSPITAL_COURSE.search(heading))
            continue
        if skipping:
            continue
        current = ""
        for line in block["lines"]:
            x0, y0, x1, y1 = line["bbox"]
            if _in_any(((x0 + x1) / 2, (y0 + y1) / 2), table_rects):
                continue
            text = _tidy("".join(span["text"] for span in line["spans"]))
            if not text:
                continue
            if LIST_MARKER.match(text) and current:
                pieces.append(current)
                current = ""
            current = f"{current} {text}".strip()
        if current:
            pieces.append(current)
    units = []
    for piece in pieces:
        units += [Unit(page.number + 1, part) for part in SENTENCE_END.split(piece) if part]
    return units


def read_units(pdf_bytes: bytes) -> list[Unit]:
    units: list[Unit] = []
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
        for page in document:
            if not DOSE.search(page.get_text("text")):
                continue  # finding tables is slow, and a page with no dose has nothing to flag
            rows, rects = _table_rows(page)
            units += rows + _text_units(page, rects)
    return units


def _names(profile: ExtractedProfile) -> set[str]:
    """What a line must contain to be about an extracted medicine."""
    names: set[str] = set()
    for medicine in profile.medicines:
        written = _squash(medicine.name_as_written)
        first_word = _squash(medicine.name_as_written.split()[0]) if written else ""
        names |= {n for n in (written, first_word) if len(n) >= 5}
        names |= {n for n in (_squash(o) for o in medicine.other_names) if len(n) >= 4}
    return names


def _quotes(profile: ExtractedProfile, *, medicines: bool) -> list[str]:
    found = []
    for section in SOURCED_SECTIONS:
        if section == "medicines" and not medicines:
            continue
        for item in getattr(profile, section):
            quote = _squash(item.source_quote)
            if len(quote) >= MIN_QUOTE_CHARS:
                found.append(quote)
    return found


def _is_known(word: str, names: set[str]) -> bool:
    squashed = _squash(word)
    return any(squashed in name or name in squashed for name in names)


def _row_is_accounted_for(row: str, names: set[str], quotes: list[str]) -> bool:
    squashed = _squash(row)
    return any(name in squashed for name in names) or _overlaps(row, quotes)


def _text_has_unknown_dose(text: str, names: set[str]) -> bool:
    """True if some dose in this sentence is tied to a word that is no extracted medicine.

    Each dose is judged by the one to three words just before it (three when a brand name in
    brackets sits in between), counting only words that could be a name. A dose with no such
    word before it cannot be tied to anything and is left alone.
    """
    previous_end = 0
    for dose in DOSE.finditer(text):
        window = text[previous_end : dose.start()]
        previous_end = dose.end()
        nearest = WORD.findall(window)[-(3 if window.rstrip().endswith(")") else 2) :]
        candidates = [w for w in nearest if len(w) >= 4 and w.lower() not in NOT_A_NAME]
        if candidates and not any(_is_known(word, names) for word in candidates):
            return True
    return False


def _overlaps(text: str, quotes: list[str]) -> bool:
    squashed = _squash(text)
    return any(quote in squashed or squashed in quote for quote in quotes if len(squashed) >= 8)


def _needs_warning(
    unit: Unit, names: set[str], row_quotes: list[str], other_quotes: list[str]
) -> bool:
    if not DOSE.search(unit.text):
        return False
    if unit.is_table_row:
        return not _row_is_accounted_for(unit.text, names, row_quotes)
    # A diet limit, warning or note that has its own item accounts for its own line. A medicine's
    # quote does not: one sentence can name a second medicine the quote was never about.
    return not _overlaps(unit.text, other_quotes) and _text_has_unknown_dose(unit.text, names)


def _excerpt(text: str) -> str:
    if len(text) <= EXCERPT_CHARS:
        return text
    return text[:EXCERPT_CHARS].rsplit(" ", 1)[0] + " …"


def find_missed_lines(pdf_bytes: bytes, profile: ExtractedProfile) -> list[MissedLine]:
    """Lines with a dose that no extracted item accounts for, in page order."""
    names = _names(profile)
    row_quotes, other_quotes = _quotes(profile, medicines=True), _quotes(profile, medicines=False)
    found: list[MissedLine] = []
    for unit in read_units(pdf_bytes):
        if not _needs_warning(unit, names, row_quotes, other_quotes):
            continue
        line = MissedLine(page=unit.page, excerpt=_excerpt(unit.text))
        if line not in found:
            found.append(line)
    return found[:MAX_LINES]
