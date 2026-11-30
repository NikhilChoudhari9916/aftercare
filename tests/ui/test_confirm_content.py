from ui.api_client import DraftItem
from ui.content import (
    CONFIRMED_NEXT,
    EDIT_FIELDS,
    GROUP_INTRO,
    MEDICINE_FIX_TITLE,
    MEDICINE_FIX_WARNING,
    MISSING_FACT,
    PER_ITEM_SECTIONS,
    REMOVE_NOTE,
    SECTION_ORDER,
    STEP_NAMES,
    VISIT_CONFIRM_NOTE,
    build_steps,
    item_lines,
    medicine_facts,
    needs_close_look,
    review_counts,
    step_heading,
)


def test_the_two_facts_that_must_be_right_are_shown_as_the_papers_say_them():
    data = {"dose": "40 mg", "frequency": "once daily", "timing": "in the morning"}
    assert medicine_facts(data) == [
        ("Dose", "40 mg", False),
        ("How often", "once daily in the morning", False),
    ]


def test_a_missing_dose_or_frequency_is_marked_so_the_patient_notices_the_gap():
    facts = medicine_facts({"dose": None, "frequency": None, "timing": None})
    assert facts == [("Dose", MISSING_FACT, True), ("How often", MISSING_FACT, True)]


def test_a_stopped_medicine_without_a_schedule_is_not_flagged_as_a_gap():
    data = {"dose": "5 mg", "frequency": None, "timing": None, "status": "STOPPED"}
    assert medicine_facts(data)[1] == ("How often", "Stopped, no schedule", False)
    # but a missing dose is still a gap, and so is a missing schedule on a medicine in use
    assert medicine_facts({**data, "dose": None})[0] == ("Dose", MISSING_FACT, True)
    assert medicine_facts({**data, "status": "CONTINUED"})[1] == ("How often", MISSING_FACT, True)


def test_only_the_timing_words_are_missing_when_the_frequency_is_there():
    facts = medicine_facts({"dose": "5 mg", "frequency": "twice a day", "timing": None})
    assert facts[1] == ("How often", "twice a day", False)


def test_a_line_at_the_top_counts_items_whose_words_could_not_be_found():
    assert needs_close_look(["verified", "verified"]) is None
    assert needs_close_look([]) is None
    one = needs_close_look(["verified", "not_found"])
    assert one.startswith("1 item needs a close look")
    many = needs_close_look(["not_found", "not_found", "verified"])
    assert many.startswith("2 items need a close look")


def test_the_time_of_day_choice_is_no_longer_a_box_on_the_check_screen():
    labels = [label for _, label in EDIT_FIELDS["medicines"]]
    assert not any("time of day" in label.lower() for label in labels)
    assert any("papers" in label.lower() for label in labels)  # only the papers' own wording


def test_changing_a_medicine_is_framed_as_a_mismatch_with_the_papers():
    assert "doesn't match" in MEDICINE_FIX_TITLE
    assert "only change this if your papers say something different" in MEDICINE_FIX_WARNING.lower()
    assert "reminder times" in MEDICINE_FIX_WARNING


def test_visits_are_confirmed_as_words_and_planned_next():
    assert "words only" in VISIT_CONFIRM_NOTE
    assert "reminders" in CONFIRMED_NEXT or "plan" in CONFIRMED_NEXT


def test_a_paused_medicine_without_a_schedule_is_not_flagged_as_a_gap():
    data = {"dose": "10 mg", "frequency": None, "timing": None, "status": "PAUSED"}

    assert medicine_facts(data)[1] == ("How often", "Paused, no schedule", False)


# --- one step at a time (ADR-0052) ---


def draft_items(**counts: int) -> list[DraftItem]:
    """Items in the order the backend sends them, as many of each section as asked for."""
    return [
        DraftItem(
            id=f"{section}-{n}", section=section, data={}, quote_status="verified", confirmed=False
        )
        for section, count in counts.items()
        for n in range(count)
    ]


PATIENT_1 = dict(
    medicines=6, allergies=1, warning_signs=6, follow_ups=3, care_team=3, diet_limits=3
)


def test_patient_one_is_13_steps_not_22_cards():
    steps = build_steps(draft_items(**PATIENT_1))

    assert len(steps) == 13
    assert [s.kind for s in steps].count("item") == 10
    assert [s.kind for s in steps].count("group") == 3


def test_medicines_visits_allergies_and_pending_tests_are_one_step_each():
    steps = build_steps(draft_items(medicines=2, allergies=1, follow_ups=2, pending_results=1))

    assert [(s.kind, s.section, len(s.item_ids)) for s in steps] == [
        ("item", "medicines", 1),
        ("item", "medicines", 1),
        ("item", "allergies", 1),
        ("item", "follow_ups", 1),
        ("item", "follow_ups", 1),
        ("item", "pending_results", 1),
    ]


def test_warning_signs_phone_numbers_diet_limits_and_notes_are_checked_together():
    steps = build_steps(draft_items(warning_signs=6, care_team=3, diet_limits=3, alerts=2))

    assert [(s.kind, s.section, len(s.item_ids)) for s in steps] == [
        ("group", "warning_signs", 6),
        ("group", "care_team", 3),
        ("group", "diet_limits", 3),
        ("group", "alerts", 2),
    ]


def test_every_item_is_in_exactly_one_step_and_none_is_skipped():
    items = draft_items(**PATIENT_1, pending_results=1, alerts=2)

    steps = build_steps(items)

    in_steps = [item_id for step in steps for item_id in step.item_ids]
    assert sorted(in_steps) == sorted(item.id for item in items)


def test_a_section_with_no_items_makes_no_step_and_no_items_means_no_steps():
    assert [s.section for s in build_steps(draft_items(medicines=1, diet_limits=2))] == [
        "medicines",
        "diet_limits",
    ]
    assert build_steps([]) == []


def test_every_section_is_either_a_step_each_or_a_group_with_an_intro():
    for section in SECTION_ORDER:
        assert section in PER_ITEM_SECTIONS or section in GROUP_INTRO
    assert set(STEP_NAMES) == set(PER_ITEM_SECTIONS)


def test_the_step_heading_says_where_the_patient_is():
    assert step_heading(4, 13, "Medicine") == "Step 4 of 13 · Medicine"


def test_the_review_counts_kept_fixed_and_removed():
    decisions = {"a": "keep", "b": "keep", "c": "keep", "d": "remove", "e": "remove"}

    assert review_counts(decisions, fixed={"b"}) == (2, 1, 2)
    assert review_counts({"a": "keep"}, fixed=set()) == (1, 0, 0)
    assert review_counts({}, fixed=set()) == (0, 0, 0)


def test_a_fix_on_a_removed_item_counts_only_as_removed():
    assert review_counts({"a": "remove"}, fixed={"a"}) == (0, 0, 1)


def test_the_remove_note_says_the_papers_are_not_changed_and_where_changes_are_listed():
    assert "Your papers stay as they are" in REMOVE_NOTE
    assert "Changes need checking" in REMOVE_NOTE


# --- the follow-up lines say what they are ---


def test_a_visit_shows_when_and_where_before_the_details():
    data = {
        "when": "Monday, 10/19/2026, any time 7 a.m. to 4 p.m.",
        "with_whom": "Riverbend Outpatient Lab, 1st floor",
    }

    assert item_lines("follow_ups", data) == [
        "When: Monday, 10/19/2026, any time 7 a.m. to 4 p.m.",
        "Where or with whom: Riverbend Outpatient Lab, 1st floor",
    ]


def test_a_visit_with_no_place_or_doctor_shows_only_when():
    assert item_lines("follow_ups", {"when": "In 1 week", "with_whom": None}) == ["When: In 1 week"]
