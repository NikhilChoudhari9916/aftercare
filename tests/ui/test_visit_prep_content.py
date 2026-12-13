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


def test_every_report_kind_has_its_own_color_and_icon():
    from ui.theme import REPORT_COLORS, REPORT_ICONS, VISIT_PREP_CSS

    assert set(REPORT_COLORS) == set(REPORT_KINDS) == set(REPORT_ICONS)
    strong = [colors[2] for colors in REPORT_COLORS.values()]
    assert len(set(strong)) == len(strong)  # three kinds, three colors
    # The buttons follow REPORT_KINDS order, one rule per position.
    for index, kind in enumerate(REPORT_KINDS, start=1):
        assert (
            f'nth-child({index}) .q-btn__content::before {{ content: "{REPORT_ICONS[kind]}"'
            in VISIT_PREP_CSS
        )
        assert f"nth-child({index}) {{ --q-primary: {REPORT_COLORS[kind][2]}; }}" in VISIT_PREP_CSS


def test_taken_and_missed_doses_have_chip_colors():
    from ui.theme import DOSE_STATUS_COLORS

    assert set(DOSE_STATUS_COLORS) == {"TAKEN", "MISSED"}


def test_the_theme_applies_the_visit_prep_styles():
    import inspect

    from ui import theme

    assert "CSS + VISIT_PREP_CSS" in inspect.getsource(theme.apply_theme)
