"""Allergies, pending results and special notes (ADR-0050): shown as the papers state them.

Nothing here compares an allergy with a medicine. The app repeats the papers' words and never
says that something is, or is not, safe for the patient.
"""

import pytest
from fastapi.testclient import TestClient

from app.extraction.schema import (
    SECTION_MODELS,
    ExtractedAlert,
    ExtractedAllergy,
    ExtractedPendingResult,
)
from app.prompts import load_prompt
from app.qa.chunker import build_chunks
from app.qa.profile_text import render_profile_text
from app.summary.schedule import build_schedule
from app.summary.summary import build_summary
from tests.auth.helpers import FakeProvider
from tests.documents.test_upload_api import decide_all, owner, upload
from tests.fakes import FakeLLM
from tests.samples import patient1_profile
from tests.summary.helpers import confirmed
from ui.content import (
    EDIT_FIELDS,
    SECTION_ORDER,
    SECTION_TITLES,
    apply_edits,
    item_headline,
    item_lines,
)

ALLERGY = ExtractedAllergy(text="Penicillin: rash", source_quote="Penicillin: rash", source_page=1)
NO_ALLERGIES = ExtractedAllergy(
    text="No known drug allergies (NKDA)",
    source_quote="No known drug allergies (NKDA)",
    source_page=1,
)
PENDING = ExtractedPendingResult(
    what="Sputum culture",
    who_follows_up="the clinic will call with the result",
    source_quote="Sputum cx pending",
    source_page=2,
)
PENDING_ALONE = ExtractedPendingResult(
    what="Lipid panel", who_follows_up=None, source_quote="Lipid panel pending", source_page=2
)
ALERT = ExtractedAlert(
    text="Fall risk (uses walker).", source_quote="Fall risk (uses walker)", source_page=1
)


def lines(summary, key):
    section = next((s for s in summary.sections if s.key == key), None)
    return [] if section is None else [line.text for line in section.lines]


def with_new_sections():
    return confirmed(allergies=[ALLERGY], pending_results=[PENDING], alerts=[ALERT])


# --- the Summary ---


def test_the_summary_shows_each_new_section_in_the_papers_words():
    summary = build_summary(with_new_sections())

    assert lines(summary, "allergies") == ["Your papers say: Penicillin: rash."]
    assert lines(summary, "alerts") == ["Your papers say: Fall risk (uses walker)."]
    assert lines(summary, "pending_results") == [
        "Not back yet: Sputum culture. Your papers say: the clinic will call with the result."
    ]
    titles = {s.key: s.title for s in summary.sections}
    assert titles["allergies"] == "Allergies in your papers"
    assert titles["pending_results"] == "Tests still waiting for results"
    assert titles["alerts"] == "Special notes in your papers"


def test_a_pending_test_with_no_follow_up_words_has_just_the_test():
    summary = build_summary(confirmed(pending_results=[PENDING_ALONE]))

    assert lines(summary, "pending_results") == ["Not back yet: Lipid panel."]


def test_the_papers_statement_of_no_allergies_is_shown_as_it_is_written():
    summary = build_summary(confirmed(allergies=[NO_ALLERGIES]))

    assert lines(summary, "allergies") == ["Your papers say: No known drug allergies (NKDA)."]


def test_a_profile_with_none_of_them_has_no_such_sections():
    keys = [s.key for s in build_summary(confirmed()).sections]

    assert not {"allergies", "pending_results", "alerts"} & set(keys)


def test_an_allergy_never_changes_a_medicine_card_or_the_schedule():
    """The app only repeats the papers. It never checks an allergy against a medicine."""
    without, with_allergy = confirmed(), confirmed(allergies=[ALLERGY], alerts=[ALERT])

    assert build_summary(with_allergy).medicines == build_summary(without).medicines
    assert build_schedule(with_allergy) == build_schedule(without)


# --- what Ask can find, and what the model is shown ---


def test_the_search_text_includes_the_new_sections():
    chunks = build_chunks([], with_new_sections())
    by_section = {chunk.section: chunk.text for chunk in chunks}

    assert by_section["Allergies in your papers"] == "Penicillin: rash"
    assert by_section["Tests still waiting for results"] == (
        "Sputum culture. the clinic will call with the result"
    )
    assert by_section["Special notes in your papers"] == "Fall risk (uses walker)."


def test_the_profile_text_lists_them_as_the_papers_state_them():
    text = render_profile_text(with_new_sections())

    assert "Allergies (as the papers state them): Penicillin: rash" in text
    assert "Tests still pending: Sputum culture (the clinic will call with the result)" in text
    assert "Special notes in the papers: Fall risk (uses walker)." in text


# --- the whole path: read, confirm, summary ---


def test_the_new_sections_reach_the_confirmation_screen_and_the_summary(
    client: TestClient, provider: FakeProvider, llm: FakeLLM
):
    patient_id = owner(client, provider)
    real_quotes = patient1_profile().model_copy(
        update={
            "allergies": [NO_ALLERGIES],
            "pending_results": [
                PENDING.model_copy(
                    update={"source_quote": "Tests still pending at discharge", "source_page": 3}
                )
            ],
            "alerts": [
                ALERT.model_copy(update={"source_quote": "Do not smoke.", "source_page": 2})
            ],
        }
    )
    llm.queue_extraction(real_quotes)
    assert upload(client, patient_id).status_code == 202

    extraction = client.get(f"/patients/{patient_id}/extraction").json()
    sections = {item["section"] for item in extraction["items"]}
    assert {"allergies", "pending_results", "alerts"} <= sections
    assert (
        client.put(f"/patients/{patient_id}/profile", json=decide_all(extraction)).status_code
        == 200
    )

    summary = client.get(f"/patients/{patient_id}/summary").json()
    keys = [section["key"] for section in summary["sections"]]
    assert {"allergies", "pending_results", "alerts"} <= set(keys)


# --- the confirmation screen's wording ---


def test_every_section_the_screen_shows_has_a_title_and_editable_fields():
    assert set(SECTION_ORDER) == set(SECTION_TITLES) == set(EDIT_FIELDS) == set(SECTION_MODELS)


def test_a_pending_test_shows_the_test_and_who_will_tell_the_patient():
    data = {"what": "Sputum culture", "who_follows_up": "the clinic will call"}

    assert item_headline("pending_results", data) == "Sputum culture"
    assert item_lines("pending_results", data) == ["the clinic will call"]
    assert item_lines("pending_results", {"what": "Sputum culture", "who_follows_up": None}) == []


def test_the_patient_can_clear_who_will_tell_them_but_not_the_test_itself():
    data = {"what": "Sputum culture", "who_follows_up": "the clinic will call"}

    assert apply_edits(data, {"who_follows_up": ""}) == {**data, "who_follows_up": None}
    assert apply_edits(data, {"what": ""}) is None  # a required field is left as it was


# --- the prompt ---


def test_v3_is_v2_with_three_rules_added_and_nothing_else_changed():
    v2 = load_prompt("extraction_system_prompt_v2.txt").splitlines()
    v3 = load_prompt("extraction_system_prompt_v3.txt").splitlines()

    added = [line for line in v3 if line not in v2]

    assert [line for line in v3 if line in v2] == v2
    assert len(added) == 3
    assert [line.split(":")[0] for line in added] == [
        "11. notes, kind ALLERGY",
        "12. notes, kind PENDING_RESULT",
        "13. notes, kind ALERT",
    ]
    assert "never decide whether a medicine suits the patient" in added[2]


@pytest.mark.parametrize("section", ["allergies", "pending_results", "alerts"])
def test_each_new_section_is_a_sourced_section_so_its_quote_is_checked(section: str):
    assert section in SECTION_MODELS
