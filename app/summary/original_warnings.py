"""Recover an urgent instruction's complete original sentence, without choosing a tier.

A symptom fragment alone cannot establish a destination. An unchanged fragment can locate
the sentence that explicitly connects it to an action in this patient's current document.
"""

import json
import re

from sqlmodel import Session, select

from app.documents.changes import change_notices, edited_item_markers, mentions_any
from app.extraction.injection_scan import PATTERNS
from app.extraction.schema import ExtractedWarningSign
from app.models import DocumentPage, ProfileItem, ProfileVersion, RetrievalState
from app.summary.profile import ConfirmedProfile, load_confirmed_profile

CALL_911_CUE = re.compile(
    r"^(?:(?:he|you)\s+(?:should|must)\s+|please\s+)?call\s+911\s+"
    r"(?:right away\s+)?(?:for|if)\s+",
    re.I,
)
ORIGINAL_DESTINATION = re.compile(
    r"^(?:return to (?:the )?ED|seek immediate medical attention)\b", re.I
)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _literal_matches(quote: str, text: str) -> list[re.Match]:
    return list(re.finditer(r"(?<!\w)" + re.escape(quote) + r"(?!\w)", text, re.I))


def complete_warning(text: str, warning: ExtractedWarningSign) -> ExtractedWarningSign | None:
    """Only an affirmative original instruction can supply a missing action.

    Keep the entire condition list and its qualifiers, rather than assigning the first action
    on a page to every symptom. Separate sentences and care-team instructions cannot supply it.
    """
    quote, symptom = _flat(warning.source_quote), _flat(warning.text).rstrip(".,; ")
    if min(len(quote), len(symptom)) < 6 or len(quote) > 1200:
        return None
    if len(_literal_matches(quote, _flat(text))) != 1:
        return None
    candidates = []
    historical = False
    for paragraph in re.split(r"\n[ \t]*\n", text):
        if re.search(r"(?im)^[ \t]*(?:hospital course|billing)\b[^\n]*$", paragraph):
            historical = True
        if re.search(
            r"(?im)^[ \t]*(?:when to call[^\n]*|emergencies|instructions)[ \t]*$", paragraph
        ):
            historical = False
        if historical:
            continue
        paragraph = _flat(paragraph)
        matches = _literal_matches(quote, paragraph)
        if len(matches) != 1:
            continue
        anchor = matches[0]
        start = 0
        ends = [m.start() for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z])", paragraph)]
        for end in [*ends, len(paragraph)]:
            sentence = paragraph[start:end].strip().lstrip("• ")
            if (
                start < anchor.end()
                and anchor.start() < end
                and sentence.endswith((".", "!", "?"))
                and len(sentence) <= 1200
                and _literal_matches(symptom, sentence)
                and not any(p.search(sentence) for p in PATTERNS.values())
            ):
                call = CALL_911_CUE.match(sentence)
                if call:
                    conditions = sentence[call.end() :].rstrip(".!? ")
                    # A second destination in this sentence makes the scope ambiguous.
                    if not re.search(r"\b(?:call|contact|return|seek|dial)\b", conditions, re.I):
                        candidates.append(
                            warning.model_copy(
                                update={
                                    "text": conditions,
                                    "source_quote": sentence,
                                }
                            )
                        )
                elif ORIGINAL_DESTINATION.match(sentence):
                    candidates.append(warning.model_copy(update={"source_quote": sentence}))
            start = end
    return candidates[0] if len(candidates) == 1 else None


def with_original_warning_context(
    db: Session, patient_id: str, profile: ConfirmedProfile
) -> ConfirmedProfile:
    """Enrich display evidence only; never update stored values, tiers or patient edits."""
    current = load_confirmed_profile(db, patient_id)
    if current is None or current.version_id != profile.version_id or current.review_blocks_answers:
        return profile
    version = db.exec(
        select(ProfileVersion).where(
            ProfileVersion.id == profile.version_id,
            ProfileVersion.patient_id == patient_id,
        )
    ).one()
    state = db.get(RetrievalState, version.id)
    if state is None or state.patient_id != patient_id or not state.include_document_text:
        return profile
    _, changed = change_notices(db, version)
    originals = [
        json.loads(item.data)
        for item in db.exec(
            select(ProfileItem).where(
                ProfileItem.patient_id == patient_id,
                ProfileItem.profile_version_id == version.id,
                ProfileItem.section == "warning_signs",
                ProfileItem.confirmed == True,  # noqa: E712
            )
        ).all()
        if item.id not in changed
    ]
    pages = {
        page.number: page.text
        for page in db.exec(
            select(DocumentPage).where(
                DocumentPage.patient_id == patient_id,
                DocumentPage.document_id == version.document_id,
            )
        ).all()
    }
    markers = edited_item_markers(db, version)
    warnings = []
    for warning in profile.warning_signs:
        recovered = None
        if warning.tier == "CALL_911" and warning.model_dump() in originals:
            recovered = complete_warning(pages.get(warning.source_page, ""), warning)
            if recovered and mentions_any(recovered.source_quote, markers):
                recovered = None
        if recovered is None and CALL_911_CUE.match(_flat(warning.source_quote)):
            # An action fragment cannot bypass current-page, edit or complete-context
            # verification. This changes display evidence, never stored patient values.
            warning = warning.model_copy(update={"source_quote": ""})
        warnings.append(recovered or warning)
    return profile.model_copy(update={"warning_signs": warnings})
