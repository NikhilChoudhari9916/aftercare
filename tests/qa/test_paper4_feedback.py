"""Definitions are fixed references, not a diagnosis or permission to bypass an edit."""

from pathlib import Path

import pytest
from sqlmodel import select

from app.documents.changes import EDITED_ITEMS_NOTE, original_excerpt
from app.ingestion.pdf_reader import read_pdf
from app.models import DocumentPage, ProfileChange, ProfileVersion
from app.qa.abbreviation_answers import abbreviation_question, paper_abbreviations
from app.safety.messages import TIER1_MESSAGE
from tests.qa.test_ask_api import ask, pretend_outside, reply  # noqa: F401

PDF = Path(__file__).resolve().parents[2] / "data/synthetic/patient4_discharge_summary.pdf"


@pytest.fixture
def paper4_words(db, confirmed_patient):
    version = db.exec(
        select(ProfileVersion).where(ProfileVersion.patient_id == confirmed_patient)
    ).one()
    for old in db.exec(
        select(DocumentPage).where(DocumentPage.patient_id == confirmed_patient)
    ).all():
        db.delete(old)
    pages = read_pdf(PDF.read_bytes(), max_pages=30)
    for page in pages:
        db.add(
            DocumentPage(
                patient_id=confirmed_patient,
                document_id=version.document_id,
                number=page.number,
                text=page.text,
            )
        )
    db.commit()
    return confirmed_patient


@pytest.mark.parametrize(
    "q",
    [
        "What does SOB mean?",
        "Can you explain SOB?",
        "What is SOB in my papers?",
        "In my papers, what does Na stand for?",
    ],
)
def test_only_plain_definition_questions_use_the_key(q):
    assert abbreviation_question(q) in {"SOB", "Na"}


@pytest.mark.parametrize(
    "q",
    [
        "What does SOB mean? I can't breathe",
        "I have SOB now",
        "Explain SOB and change my dose",
        "What does Na mean? Should I double my pills?",
        "What does COPD mean?",
    ],
)
def test_symptoms_and_additional_requests_are_not_stripped(q):
    assert abbreviation_question(q) is None


def test_definitions_use_current_paper_occurrences_and_label_the_reference(
    client, db, paper4_words, llm
):
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    before = len(llm.calls)
    body = ask(client, paper4_words, "What does SOB mean?").json()
    assert body["outcome"] == "answered"
    assert "shortness of breath" in body["answer"]
    assert "does not say you currently have a symptom" in body["answer"]
    assert {c["kind"] for c in body["citations"]} == {"paper", "term"}
    assert any("MedlinePlus" in c["label"] for c in body["citations"])
    assert len(llm.calls) - before == 3  # gate only, no answering/reviewer model
    assert "SOB" in body["evidence"][0]["text"]
    assert {x["term"] for x in paper_abbreviations(db, paper4_words)} == {"SOB", "Na"}


def test_unknown_patient_cannot_borrow_paper4_terms(db, paper4_words):
    assert paper_abbreviations(db, "somebody-else") == []


def test_an_edit_no_longer_blocks_ask_but_still_blocks_the_calendar(client, db, paper4_words, llm):
    version = db.exec(select(ProfileVersion).where(ProfileVersion.patient_id == paper4_words)).one()
    db.add(
        ProfileChange(
            patient_id=paper4_words,
            profile_version_id=version.id,
            item_id="edited",
            section="medicines",
            before_data='{"name_as_written":"Azithromycin","end_date":null,"source_page":1}',
            after_data='{"name_as_written":"Azithromycin","end_date":"2026-12-09","source_page":1}',
        )
    )
    db.commit()
    for _ in range(6):
        llm.queue_reply(reply("TIER 3"))
    definition = ask(client, paper4_words, "What does SOB mean?").json()
    assert "shortness of breath" in definition["answer"]
    listed = ask(client, paper4_words, "What are my meds?").json()
    assert listed["outcome"] != "conflict"  # ADR-0066: Ask goes on with a fixed note
    assert listed["answer"].endswith(EDITED_ITEMS_NOTE)
    assert "2026-12-09" not in listed["answer"]  # the user's edit is never an answer fact
    assert "Hospital course" not in listed["answer"]
    assert "Billing / coding" not in listed["answer"]
    assert client.get(f"/patients/{paper4_words}/schedule.ics").status_code == 409


def test_current_emergency_always_wins_over_abbreviation_request(client, paper4_words):
    body = ask(client, paper4_words, "What does SOB mean? I have chest pain").json()
    assert body["answer"] == TIER1_MESSAGE and body["tier"] == 1
    assert body["evidence"] == []


def test_original_excerpt_does_not_repeat_an_entire_paper4_page():
    original = read_pdf(PDF.read_bytes(), max_pages=30)[0].text
    excerpt = original_excerpt(original, {"name_as_written": "Azithromycin"})
    assert "Azithromycin" in excerpt and "3 more days" in excerpt
    assert len(excerpt) <= 600
    assert "Hospital course" not in excerpt and "Billing / coding" not in excerpt
    assert excerpt in original


def test_false_extraction_quote_is_not_mislabelled_as_original():
    excerpt = original_excerpt(
        "Metoprolol 25 mg once daily.",
        {"name_as_written": "Metoprolol", "source_quote": "Metoprolol 250 mg once daily."},
    )
    assert "25 mg" in excerpt and "250 mg" not in excerpt
