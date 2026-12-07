"""The report form's wording, chosen after the external-user sessions (Users 5-7)."""

from ui.content import (
    CLEAR_FORM,
    DOSE_HINT,
    REPORT_KINDS,
    REVIEW_REPORT,
    WHEN_HINT,
    WHEN_LABEL,
)
from ui.pages.visit_prep import KINDS, PATHS


def test_every_report_kind_has_a_label_and_a_backend_path():
    assert set(REPORT_KINDS) == {"SYMPTOM", "DOSE", "QUESTION"}
    assert KINDS == REPORT_KINDS
    assert set(PATHS) == set(KINDS)


def test_the_dose_option_says_taken_or_missed_and_the_hint_names_it():
    # No tester found the dose option; two typed the dose into the symptom note.
    assert "took or missed" in REPORT_KINDS["DOSE"]
    assert REPORT_KINDS["DOSE"] in DOSE_HINT


def test_the_buttons_say_what_they_do():
    # The top menu already has a "Review" link (checking the papers), so the button names
    # what it reviews.
    assert REVIEW_REPORT == "Review report"
    assert "new report" not in CLEAR_FORM.lower()
    assert "saving" not in REVIEW_REPORT.lower()


def test_the_date_box_explains_blank_and_earlier_times():
    assert "optional" in WHEN_LABEL
    assert "blank" in WHEN_HINT and "just now" in WHEN_HINT
    assert "earlier" in WHEN_HINT
    assert "time zone" in WHEN_HINT
