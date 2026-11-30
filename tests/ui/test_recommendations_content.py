"""The Recommendations page and the "I have read and understand" wording (ADR-0056)."""

import pytest

from ui.content import (
    GROUP_OK,
    LOOKS_RIGHT,
    READ_UNDERSTOOD,
    group_ok_label,
    keep_label,
    recommendation_text,
)


@pytest.mark.parametrize("section", ["allergies", "warning_signs", "alerts"])
def test_allergies_warning_signs_and_special_notes_ask_for_a_read_and_understood(section):
    assert keep_label(section) == READ_UNDERSTOOD == "I have read and understand"
    assert group_ok_label(section) == READ_UNDERSTOOD


@pytest.mark.parametrize(
    "section", ["medicines", "follow_ups", "pending_results", "care_team", "diet_limits"]
)
def test_everything_else_is_still_checked_against_the_papers(section):
    assert keep_label(section) == LOOKS_RIGHT == "Looks right"
    assert group_ok_label(section) == GROUP_OK == "These match my papers"


def test_a_summary_line_shows_the_limit_in_the_papers_own_words():
    line = "Your papers say: Drink 6 to 8 glasses of fluid a day unless told otherwise."

    assert recommendation_text(line) == "Drink 6 to 8 glasses of fluid a day unless told otherwise"


def test_a_line_without_the_lead_in_or_a_full_stop_is_left_alone():
    assert recommendation_text("Limit salt") == "Limit salt"
    assert recommendation_text("Limit salt...") == "Limit salt..."
