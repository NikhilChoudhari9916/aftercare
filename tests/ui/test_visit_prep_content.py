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


def test_the_page_is_four_steps_in_visit_order():
    from ui.content import VISIT_PREP_STEPS

    titles = [title for title, _ in VISIT_PREP_STEPS]
    assert titles == [
        "Check your visits",
        "Note what happened",
        "Write your questions",
        "Bring it with you",
    ]


def test_the_symptom_and_dose_step_uses_the_same_kinds_and_order():
    from ui.content import HAPPENED_KINDS

    # Same labels and order, so the per-position button colors still match.
    assert list(HAPPENED_KINDS) == list(REPORT_KINDS)[: len(HAPPENED_KINDS)]
    assert all(HAPPENED_KINDS[kind] == REPORT_KINDS[kind] for kind in HAPPENED_KINDS)


def test_the_symptom_hint_asks_what_a_clinician_needs():
    from ui.content import SYMPTOM_HINT

    # NHS "What to ask your doctor": when it started, how bad it is, what helps.
    for words in ("when it started", "how bad", "better or worse"):
        assert words in SYMPTOM_HINT


def test_suggested_questions_start_with_ask_me_3_and_give_no_advice():
    from ui.content import SUGGESTED_QUESTIONS, SUGGESTED_SOURCE

    assert SUGGESTED_QUESTIONS[:3] == (
        "What is my main problem?",
        "What do I need to do?",
        "Why is it important for me to do this?",
    )
    assert all(question.endswith("?") for question in SUGGESTED_QUESTIONS)
    assert "Ask Me 3" in SUGGESTED_SOURCE


def test_the_step_layout_and_print_rules_exist():
    from ui.theme import VISIT_PREP_CSS

    for rule in (".ac-steps", ".ac-step-number", ".ac-form-box", ".ac-summary-row", "@media print"):
        assert rule in VISIT_PREP_CSS
