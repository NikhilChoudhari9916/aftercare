"""Narrow an already retrieved visit passage to a complete, verified original row."""

from sqlmodel import Session

from app.qa.bm25 import tokens
from app.qa.excerpts import Evidence, ExcerptAnswer
from app.qa.references import named_medicines
from app.qa.sources import PAPERS, SourceBook
from app.safety.rules import Tier
from app.summary.original_visits import original_visits
from app.summary.profile import ConfirmedProfile

COMMON = frozenset(
    "the a an my your when where what is are next follow up appointment appointments "
    "visit visits test tests care".split()
)


def visit_fallback(
    db: Session,
    patient_id: str,
    profile: ConfirmedProfile,
    question: str,
    sources: SourceBook,
    tier: Tier,
    ask: str,
    focus: str | None = None,
) -> ExcerptAnswer | None:
    if (
        not sources.paper_search_completed
        or tier != Tier.GENERAL
        or ask != "OTHER"
        or focus is not None
        or named_medicines(profile, question)
    ):
        return None
    words = set(tokens(question)) - COMMON
    candidates = []
    for row in original_visits(db, patient_id, profile):
        score = len(words & (set(tokens(row.what)) - COMMON))
        if not score or not set(tokens(row.what)).issubset(set(tokens(row.text))):
            continue
        flat = " ".join(row.text.split())
        for cid, passage in sources.texts.items():
            meta = sources.meta.get(cid, {})
            if (
                meta.get("kind") == PAPERS
                and meta.get("original_document") is True
                and meta.get("page") == row.page
                and flat in " ".join(passage.split())
            ):
                candidates.append((score, row, cid))
                break
    if not candidates:
        return None
    best = max(score for score, _, _ in candidates)
    winners = [(row, cid) for score, row, cid in candidates if score == best]
    if len(winners) != 1:
        return None  # do not choose between equally plausible appointments
    row, cid = winners[0]
    display = row.display_text or row.text
    text = f"Original visit instructions from your papers:\n\n{display} [{cid}]"
    if row.clarification:
        text += f"\n\n{row.clarification} [{cid}]"
    return ExcerptAnswer(text, [cid], evidence=[Evidence(id=cid, page=row.page, text=row.text)])
