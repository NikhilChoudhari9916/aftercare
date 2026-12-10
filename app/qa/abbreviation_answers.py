"""Two verified reference definitions, used only for literal terms in current papers."""

import json
import re
from pathlib import Path

from sqlmodel import Session, select

from app.documents.changes import edited_item_markers, mentions_any
from app.extraction.injection_scan import PATTERNS
from app.models import DocumentPage, ProfileStatus, ProfileVersion

KEY = json.loads((Path(__file__).resolve().parents[2] / "data/abbreviation_key.json").read_text())


def abbreviation_question(question: str) -> str | None:
    text = " ".join(question.strip(' \t\n.?!‘’“”"').split())
    match = re.fullmatch(
        r"(?:in my (?:discharge )?papers[,]? )?(?:what does (SOB|Na) (?:mean|stand for)"
        r"|what is (SOB|Na)|(?:can you )?explain (SOB|Na))"
        r"(?: in (?:my |the )?(?:discharge )?(?:papers|document))?",
        text,
        re.I,
    )
    if not match:
        return None
    raw = next(x for x in match.groups() if x)
    return "SOB" if raw.upper() == "SOB" else "Na"


def paper_abbreviations(db: Session, patient_id: str) -> list[dict]:
    version = db.exec(
        select(ProfileVersion)
        .where(
            ProfileVersion.patient_id == patient_id,
            ProfileVersion.status == ProfileStatus.CONFIRMED,
        )
        .order_by(ProfileVersion.version.desc())
    ).first()
    if version is None:
        return []
    pages = db.exec(
        select(DocumentPage)
        .where(
            DocumentPage.patient_id == patient_id,
            DocumentPage.document_id == version.document_id,
        )
        .order_by(DocumentPage.number)
    ).all()
    markers = edited_item_markers(db, version)
    found = {}
    for page in pages:
        for line in page.text.splitlines():
            if any(p.search(line) for p in PATTERNS.values()):
                continue
            if mentions_any(line, markers):
                continue  # an edited or removed detail is never quoted back (ADR-0066)
            for term, entry in KEY.items():
                if term not in found and re.search(r"(?<!\w)" + term + r"(?!\w)", line):
                    found[term] = {
                        "term": term,
                        **entry,
                        "page": page.number,
                        "quote": line.strip() if len(line.strip()) <= 400 else term,
                    }
    return list(found.values())
