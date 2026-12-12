from app.extraction.schema import MedStatus
from app.qa.profile_text import render_profile_text
from tests.samples import medicine
from tests.summary.helpers import confirmed, with_medicine


def lines(text: str) -> list[str]:
    return text.splitlines()


def test_each_medicine_has_its_names_dose_timing_and_status():
    text = render_profile_text(confirmed())

    assert "Medicines (confirmed by patient):" in text
    assert (
        "1. furosemide 40 mg | also known as: LASIX | once daily in the morning"
        " | CHANGED: Previously 20 mg once daily."
    ) in lines(text)
    assert (
        "5. acetaminophen 500 mg | also known as: TYLENOL | every 6 hours as needed | AS NEEDED"
    ) in lines(text)
    assert "6. amlodipine 5 mg | also known as: NORVASC | STOPPED" in lines(text)


def test_a_change_note_that_only_repeats_the_status_is_left_out():
    profile = with_medicine("daily", status=MedStatus.NEW, change_note="NEW")

    assert "1. testol 10 mg | daily | NEW" in lines(render_profile_text(profile))


def test_the_discharge_date_is_written_in_words():
    assert "Discharged: October 12, 2026" in render_profile_text(confirmed())


def test_warning_signs_are_grouped_by_who_to_call():
    text = render_profile_text(confirmed())

    assert "- CALL CARE TEAM: Gain more than 2 pounds in one day or 5 pounds in one week" in text
    assert "- CALL 911: Chest pain, severe shortness of breath" in text
    assert text.index("CALL CARE TEAM") < text.index("CALL 911")


def test_follow_ups_and_the_care_team_are_included():
    text = render_profile_text(confirmed())

    assert "- Cardiology follow-up: Tuesday, 10/20/2026 at 10:30 a.m. (A. Rivera, MD)" in text
    assert "Care team: " in text


def test_a_profile_with_no_medicines_says_so():
    text = render_profile_text(confirmed(medicines=[], follow_ups=[]))

    assert "(none)" in text
    assert "Follow-up visits" not in text


def test_a_paused_medicine_shows_the_papers_words_and_an_unlabelled_one_says_not_stated():
    paused = medicine(
        "lisinopril", [], "10 mg", None, MedStatus.PAUSED, "quote", note="HOLD until seen by PCP"
    )
    unlabelled = medicine("testol", [], "5 mg", None, MedStatus.NOT_STATED, "quote")

    text = render_profile_text(confirmed(medicines=[paused, unlabelled], follow_ups=[]))

    assert "1. lisinopril 10 mg | PAUSED: HOLD until seen by PCP" in lines(text)
    assert "2. testol 5 mg | NOT STATED" in lines(text)


def test_the_patients_own_changes_are_named_so_no_answer_credits_them_to_the_papers():
    note = "Prednisone: you added the last day, Thursday, December 17, 2026."
    text = render_profile_text(confirmed(edit_notes=[note]))

    assert "Never say the papers state them:" in text
    assert f"- {note}" in lines(text)
    assert "changed these themselves" not in render_profile_text(confirmed())
