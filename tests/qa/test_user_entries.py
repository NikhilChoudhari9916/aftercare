"""What the patient enters is taken as the truth (ADR-0075).

The scenario from the hosted demo: the papers give a course length but no last day, the patient
adds the last day, and the medicine must stay everywhere: in the profile, the schedule, the
calendar, search and the medicine-list tool. Removing something, or replacing a value the papers
state, still keeps that out of answers.
"""

from app.documents.changes import contradicts_papers
from app.qa.retriever import Retriever
from app.summary.profile import load_confirmed_profile
from app.tools import ToolContext, default_registry
from tests.documents.test_upload_api import decide_all


def confirm_with(client, patient_id, extraction, name, **changes):
    item = next(i for i in extraction["items"] if i["data"].get("name_as_written") == name)
    response = client.put(
        f"/patients/{patient_id}/profile",
        json=decide_all(extraction, **{item["id"]: {"data": {**item["data"], **changes}}}),
    )
    assert response.status_code == 200
    return response


def test_a_last_day_the_patient_adds_keeps_the_medicine_everywhere(client, db, ready):
    patient_id, extraction = ready
    response = confirm_with(client, patient_id, extraction, "furosemide", end_date="2026-12-17")

    profile = load_confirmed_profile(db, patient_id)
    [furosemide] = [m for m in profile.medicines if m.name_as_written == "furosemide"]
    assert furosemide.end_date == "2026-12-17"
    assert profile.review_notices == [] and not profile.review_blocks_answers
    note = "furosemide: you added the last day, Thursday, December 17, 2026."
    assert profile.edit_notes[0].startswith(note)
    assert response.json()["review_notices"][0].startswith(note)

    schedule = client.get(f"/patients/{patient_id}/schedule").json()
    assert any(m["name"] == "furosemide" for m in schedule["plan_medicines"])
    assert schedule["review_notices"] == [] and schedule["edit_notes"]
    assert client.get(f"/patients/{patient_id}/schedule.ics").status_code == 200

    # Filling a gap contradicts nothing, so the medicine's own lines stay searchable ...
    found = Retriever(db).search(patient_id, "furosemide", 50)
    assert any("furosemide" in p.text.casefold() for p in found)
    # ... and the medicine-list tool still has every row (it refused after any edit before).
    result = default_registry().run(
        "read_original_medicine_entries", {}, ToolContext(db=db, patient_id=patient_id)
    )
    assert result["ok"], result
    names = {entry["name"].casefold() for entry in result["data"]["passages"]}
    assert "furosemide" in names


def test_an_untouched_medicine_keeps_its_source_quote_after_another_is_edited(client, db, ready):
    patient_id, extraction = ready
    confirm_with(client, patient_id, extraction, "furosemide", end_date="2026-12-17")

    profile = load_confirmed_profile(db, patient_id)
    quotes = {m.name_as_written: m.source_quote for m in profile.medicines}
    # Course lengths ("for 5 days") are read from the quote, so losing it would lose them.
    assert quotes["lisinopril"]
    assert quotes["furosemide"] == ""  # the edited one gives up its old quote, as before


def test_filling_a_gap_is_not_contradicting_the_papers():
    before = {"name_as_written": "Prednisone", "end_date": None, "source_quote": "x 5 more days"}

    assert not contradicts_papers(before, {**before, "end_date": "2026-12-17"})
    assert not contradicts_papers(before, {**before, "source_quote": ""})
    assert contradicts_papers({**before, "dose": "40 mg"}, {**before, "dose": "20 mg"})
