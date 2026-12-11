"""An edited or removed detail never comes back through Ask's code-written paths (ADR-0066)."""

import json

from sqlmodel import select

from app.documents.changes import mentions_any
from app.models import ProfileChange, ProfileVersion
from app.qa.abbreviation_answers import paper_abbreviations
from tests.qa.test_medicine_list_answers import rows
from tests.qa.test_paper4_feedback import paper4_words  # noqa: F401


def remove_note(db, patient_id: str, text: str) -> None:
    version = db.exec(select(ProfileVersion).where(ProfileVersion.patient_id == patient_id)).one()
    db.add(
        ProfileChange(
            patient_id=patient_id,
            profile_version_id=version.id,
            item_id="removed-note",
            section="special_notes",
            before_data=json.dumps({"text": text, "source_quote": text, "source_page": 1}),
            after_data=None,
        )
    )
    db.commit()


def test_a_marker_is_found_with_the_quote_checks_small_differences():
    text = "500 mg tablet   Do not take more than 3,000 mg in 24 hours.\n Sig: 500 mg"
    # Other punctuation and a line break inside the quote still hide the passage.
    assert mentions_any(text, ["Do not take more than 3,000 mg\nin 24 hours;"])
    # A long quote the quote check would accept (85% found) still hides it.
    assert mentions_any(text, ["do not take more than 3,000 mg in 24 hrs"])
    # A short name is matched as whole words only, never fuzzily.
    assert not mentions_any(text, ["tablets"])
    assert not mentions_any(text, ["Do not drive while taking this medicine."])


def test_a_removed_note_inside_a_medicine_row_is_not_read_back(db, confirmed_patient):
    assert rows(db, confirmed_patient)["ok"]
    remove_note(db, confirmed_patient, "Do not take more than 3,000 mg in 24 hours")
    # The acetaminophen row holds the removed limit, so the complete list cannot be verified:
    # the list and purpose replies fall back instead of quoting the removed words.
    assert not rows(db, confirmed_patient)["ok"]


def test_a_removed_line_is_not_quoted_by_the_abbreviation_reply(db, paper4_words):  # noqa: F811
    removed = "Pt p/w 3d worsening SOB, productive cough, wheeze."
    assert removed in paper_abbreviations(db, paper4_words)[0]["quote"]
    remove_note(db, paper4_words, removed)
    quotes = [entry["quote"] for entry in paper_abbreviations(db, paper4_words)]
    assert quotes and all("productive cough" not in quote for quote in quotes)
