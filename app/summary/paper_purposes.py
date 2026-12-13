"""Verbatim purposes from supported original medicine sections, without model calls."""

import re

from sqlmodel import Session, select

from app.extraction.injection_scan import PATTERNS
from app.models import DocumentPage, ProfileVersion
from app.summary.profile import load_confirmed_profile
from app.summary.summary import PaperMedicinePurpose
from app.tools.paper_medicines import medicine_table_entries
from app.tools.registry import NoInput, ToolContext, ToolError

HEADING = re.compile(r"(?im)^\s*Medicines at discharge\s*$")
END = re.compile(r"(?im)^\s*(?:Instructions|Follow-up|When to call|Activity|Food and drink)\s*$")
PURPOSE = re.compile(
    r"\b(?:to (?:help )?prevent|as needed for|is used for|is prescribed for)\b", re.I
)
NEGATION = re.compile(r"\b(?:not|never|avoid|don't|don’t)\b", re.I)


def _unsafe(text: str) -> bool:
    return any(pattern.search(text) for pattern in PATTERNS.values())


def paper_purposes(db: Session, patient_id: str) -> list[PaperMedicinePurpose]:
    """Unknown layouts, disputed profiles and ambiguous sentences supply no purpose.

    A quote retains the whole original entry/sentence, including qualifications and limits.
    These are historical paper instructions, not a new recommendation to take a medicine.
    """
    profile = load_confirmed_profile(db, patient_id)
    if profile is None or profile.review_notices:
        return []
    try:
        entries = medicine_table_entries(ToolContext(db=db, patient_id=patient_id), NoInput())
    except ToolError:
        pass
    else:
        if any(_unsafe(e.text) for e in entries.passages):
            return []
        return [
            PaperMedicinePurpose(name=e.name, quote=e.purpose_quote, page=e.page)
            for e in entries.passages
        ]

    version = db.get(ProfileVersion, profile.version_id)
    if version is None:
        return []
    pages = db.exec(
        select(DocumentPage).where(
            DocumentPage.patient_id == patient_id,
            DocumentPage.document_id == version.document_id,
        )
    ).all()
    sections = []
    for page in pages:
        heading = HEADING.search(page.text)
        if heading is None:
            continue
        body = page.text[heading.end() :]
        end = END.search(body)
        if end is None:
            continue  # No verified section boundary: do not quote a hospital-course narrative.
        body = " ".join(body[: end.start()].split())
        if _unsafe(body):
            return []
        sections.append((page.number, re.split(r"(?<=[.!?])\s+", body)))
    if not sections:
        return []
    result = []
    for medicine in profile.medicines:
        matches = []
        names = [medicine.name_as_written, *medicine.other_names]
        for page, sentences in sections:
            if page != medicine.source_page:
                continue
            for sentence in sentences:
                if len(sentence) > 4000:
                    continue
                # The named medicine must start its own instruction. A mention in another
                # medicine's warning (e.g. "while taking oxycodone") is never its purpose.
                if not any(
                    re.match(
                        r"(?:Start|Take|Continue)\s+" + re.escape(name) + r"(?![\w-])",
                        sentence,
                        re.I,
                    )
                    for name in names
                ):
                    continue
                purpose = PURPOSE.search(sentence)
                if purpose and not NEGATION.search(sentence[: purpose.end()]):
                    matches.append((page, sentence))
        # Two different purposes/instructions need review, not an arbitrary selection.
        unique = list(dict.fromkeys(matches))
        quote = unique[0][1] if len(unique) == 1 else None
        result.append(
            PaperMedicinePurpose(
                name=medicine.name_as_written,
                quote=quote,
                page=medicine.source_page,
            )
        )
    return result
