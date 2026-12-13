from ui.api_client import DraftItem
from ui.content import (
    CARD_GUIDE,
    CONFIRMED_NEXT,
    EDIT_FIELDS,
    FIELD_PLACEHOLDERS,
    GROUP_ICONS,
    GROUP_INTRO,
    HALF_HOURS,
    MEDICINE_FIX_TITLE,
    MEDICINE_FIX_WARNING,
    MEDICINE_QUESTION,
    MISSING_FACT,
    PER_ITEM_SECTIONS,
    REMOVE_NOTE,
    SECTION_ORDER,
    STEP_NAMES,
    TIER_KEY,
    TYPO_PROBLEM,
    VISIT_CONFIRM_NOTE,
    build_steps,
    field_problem,
    hours_text,
    item_lines,
    looks_like_typing_mistake,
    medicine_facts,
    medicine_page_line,
    needs_close_look,
    optional_hint,
    review_counts,
    step_heading,
)


def test_the_two_facts_that_must_be_right_are_shown_as_the_papers_say_them():
    data = {"dose": "40 mg", "frequency": "once daily", "timing": "in the morning"}
    assert medicine_facts(data) == [
        ("Strength", "40 mg", False),
        ("How often", "once daily in the morning", False),
    ]


def test_a_missing_dose_or_frequency_is_marked_so_the_patient_notices_the_gap():
    facts = medicine_facts({"dose": None, "frequency": None, "timing": None})
    assert facts == [("Strength", MISSING_FACT, True), ("How often", MISSING_FACT, True)]


def test_a_stopped_medicine_without_a_schedule_is_not_flagged_as_a_gap():
    data = {"dose": "5 mg", "frequency": None, "timing": None, "status": "STOPPED"}
    assert medicine_facts(data)[1] == ("How often", "Stopped, no schedule", False)
    # but a missing dose is still a gap, and so is a missing schedule on a medicine in use
    assert medicine_facts({**data, "dose": None})[0] == ("Strength", MISSING_FACT, True)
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
    assert "different on my papers" in MEDICINE_FIX_TITLE
    assert MEDICINE_QUESTION == "Does this match your papers?"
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


def test_a_medicine_page_line_names_the_page_of_the_papers():
    assert medicine_page_line(1) == "Page 1 of your papers"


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


def test_the_card_guide_explains_the_page_the_buttons_and_that_papers_never_change():
    words = " ".join(text for _, text in CARD_GUIDE)
    assert "page in your papers" in words
    assert "Looks right" in words and "Remove" in words
    assert "Your papers never change" in words


def test_the_warning_key_only_restates_what_the_papers_say():
    assert [tier for tier, _ in TIER_KEY] == ["CALL_911", "CALL_CARE_TEAM"]
    assert all(meaning.startswith("Your papers say") for _, meaning in TIER_KEY)
    assert set(GROUP_ICONS) == set(GROUP_INTRO)


def test_a_box_the_papers_must_have_cannot_be_left_empty_but_an_optional_one_can():
    assert field_problem("text", "  ") == "Please fill this in, or remove the item."
    assert field_problem("phone", "") is not None
    assert field_problem("dose", "") is None
    assert field_problem("end_date", None) is None


def test_every_box_has_a_length_limit():
    words = "take 1 " * 40  # real words, so only the length can be the problem
    assert field_problem("timing", words[:200]) is None
    assert "under 200" in field_problem("timing", words[:201] + "x")
    assert field_problem("text", (words * 3)[:500]) is None
    assert "under 500" in field_problem("text", (words * 3)[:501] + "x")


def test_the_last_day_must_be_a_real_date():
    assert field_problem("end_date", "2026-12-31") is None
    assert field_problem("end_date", "2026-02-30") is not None
    assert field_problem("end_date", "31/12/2026") is not None
    assert field_problem("end_date", "next week") is not None


def test_a_phone_number_must_look_like_one():
    assert field_problem("phone", "555-123-4567") is None
    assert field_problem("phone", "(617) 555-0100 ext 22") is None
    assert field_problem("phone", "+1 617 555 0100") is None
    assert field_problem("phone", "call the desk") is not None
    assert field_problem("phone", "12345") is not None


def test_every_editable_box_has_an_example_placeholder():
    keys = {key for fields in EDIT_FIELDS.values() for key, _ in fields}
    assert keys <= set(FIELD_PLACEHOLDERS)


def test_picked_hours_become_plain_words():
    assert hours_text("8:00 AM", "5:00 PM") == "8:00 AM to 5:00 PM"
    assert hours_text("8:00 AM", None) is None
    assert HALF_HOURS[0] == "12:00 AM" and HALF_HOURS[17] == "8:30 AM" and len(HALF_HOURS) == 48


def test_the_optional_hint_names_the_boxes_it_means():
    assert optional_hint("care_team") == "Hours can stay empty if your papers do not say."
    assert optional_hint("medicines") == (
        "Dose, How often, Timing words in your papers, What changed and Last day "
        "can stay empty if your papers do not say."
    )
    assert optional_hint("allergies") is None


def test_keyboard_mashing_typed_into_a_box_is_caught():
    for typed in (
        "40 mgergergergerg",
        "once dailywefwefef2f",
        "in the morning23rf23rf23reff2ef23f23",
        "dose increased. f13f2qefwrefwefwef",
        "qwrtzp",
    ):
        assert looks_like_typing_mistake(typed), typed


def test_ordinary_words_from_discharge_papers_are_not_caught():
    for typed in (
        "40 mg",
        "40mg",
        "Vitamin B12 1000 mcg",
        "once daily in the morning",
        "every 4 to 6 hours as needed for pain",
        "hydrochlorothiazide",
        "CHANGED: dose increased. Previously 20 mg once daily.",
        "Mon-Fri 8:00 AM to 5:00 PM",
        "Dr. Rivera, Heart Center",
    ):
        assert not looks_like_typing_mistake(typed), typed


def test_medical_shorthand_with_numbers_is_not_called_a_typing_mistake():
    for typed in ("every 8 hours (q8h)", "q12h", "A1c 7.2", "HbA1c", "CHA2DS2-VASc score"):
        assert not looks_like_typing_mistake(typed), typed
    assert looks_like_typing_mistake("23rf23rf")


def test_a_changed_box_is_checked_but_the_papers_own_words_never_are():
    assert field_problem("frequency", "once dailywefwefwef", "once daily") == TYPO_PROBLEM
    assert field_problem("text", "heart murmur", "chest pain") is None  # a real doubled word
    assert field_problem("text", "qwrtzp", "qwrtzp") is None  # unchanged words from the papers


def test_a_dose_needs_an_amount():
    assert field_problem("dose", "tablet", "40 mg") is not None
    assert field_problem("dose", "one tablet", "40 mg") is None
    assert field_problem("dose", "half a tablet", "40 mg") is None
    assert field_problem("dose", "20 mg", "40 mg") is None
    assert field_problem("dose", "½ tablet", "40 mg") is None
    assert field_problem("dose", "per sliding scale", "40 mg") is None


def test_unchanged_words_from_the_papers_never_block_the_step():
    # "Looks right" re-checks every box; the papers' own phone numbers must pass as written.
    for number in ("988", "TTY 711", "555-123-4567, option 2"):
        assert field_problem("phone", number, number) is None
    assert field_problem("end_date", "Dec 31", "Dec 31") is None
    long_words = "take with food " * 40
    assert field_problem("timing", long_words, long_words) is None
    # A changed box is still checked, and an empty required box is still flagged.
    assert field_problem("phone", "12345", "555-123-4567") is not None
    assert field_problem("text", "", "") == "Please fill this in, or remove the item."


def test_real_clinical_notation_typed_into_a_box_is_not_called_a_typing_mistake():
    for typed in (
        "q8h",
        "q12h",
        "q6h PRN",
        "Check HbA1c",
        "CHA2DS2-VASc",
        "G6PD deficiency",
        "T2DM",
        "H1N1",
        "4x4 gauze",
        "Dr. Mkrtchyan",
        "Klor-Con M20",
        "10mg/5ml",
    ):
        assert not looks_like_typing_mistake(typed), typed


def test_mashing_mixed_with_digits_is_still_caught():
    for typed in ("23rf23rf", "a1b2c3", "asdasdasd"):
        assert looks_like_typing_mistake(typed), typed


def test_a_dose_may_be_a_fraction_or_an_instruction_without_a_number():
    for dose in ("½ tablet", "¼ tab", "1/2 tab", "per sliding scale", "as directed", "PRN"):
        assert field_problem("dose", dose, "40 mg") is None, dose


def test_a_typed_phone_may_have_an_option_a_second_number_or_be_a_service_number():
    for number in (
        "555-123-4567, option 2",
        "555-123-4567 press 2",
        "555-123-4567 extension 22",
        "+44 20 7946 0958",
        "555-0100 or 555-0101",
        "1-800-HEART-01",
        "988",
        "TTY 711",
    ):
        assert field_problem("phone", number, "555-000-0000") is None, number
    for wrong in ("call the desk", "12345", "98", "1234567890123456"):
        assert field_problem("phone", wrong, "555-000-0000") is not None, wrong


# --- quick setup (ADR-0077) ---


def _item(section="medicines", quote_status="verified", course=None, **data):
    from ui.api_client import DraftItem

    base = {"dose": "40 mg", "frequency": "daily"} if section == "medicines" else {"text": "x"}
    return DraftItem(
        id="i1",
        section=section,
        data={**base, **data},
        quote_status=quote_status,
        confirmed=False,
        course=course,
    )


def test_only_flagged_items_and_things_to_read_need_a_look():
    from ui.content import needs_a_look

    assert not needs_a_look(_item())
    assert not needs_a_look(_item(section="care_team"))
    assert needs_a_look(_item(quote_status="not_found"))
    assert needs_a_look(_item(dose=None))
    assert needs_a_look(_item(frequency=""))
    assert needs_a_look(_item(course="needs_last_day"))
    # A stopped or paused medicine needs no dose or schedule.
    assert not needs_a_look(_item(status="STOPPED", frequency=None))
    assert not needs_a_look(_item(status="PAUSED", dose=None, frequency=None))
    for section in ("allergies", "warning_signs", "alerts"):
        assert needs_a_look(_item(section=section))


def test_the_quick_setup_lead_counts_what_is_ready_and_what_needs_a_look():
    from ui.content import quick_kept_note, quick_setup_lead

    assert quick_setup_lead(14, 3) == (
        "We found 14 items in your papers. 11 match your papers word for word and are ready. "
        "3 need a quick look."
    )
    assert quick_setup_lead(2, 1) == (
        "We found 2 items in your papers. 1 matches your papers word for word and is ready. "
        "1 needs a quick look."
    )
    assert quick_setup_lead(5, 0) == (
        "We found 5 items in your papers. Everything matches your papers word for word."
    )
    assert (
        quick_kept_note(11)
        == "Confirm also keeps the 11 items that match your papers word for word."
    )


# --- a course's first day at home gives its last day (ADR-0078) ---


def test_the_last_day_is_the_first_day_plus_the_length_less_one():
    from datetime import date

    from ui.content import course_last_day, first_day_question, last_day_sentence

    assert course_last_day("2026-12-13", 5) == date(2026, 12, 17)
    assert course_last_day("2026-12-13", 1) == date(2026, 12, 13)
    assert course_last_day("", 5) is None and course_last_day("next Tuesday", 5) is None
    assert first_day_question(5).startswith("Your papers say this course lasts 5 days.")
    assert first_day_question(1).startswith("Your papers say this course lasts 1 day.")
    assert last_day_sentence(date(2026, 12, 17)).startswith(
        "Your last dose would be Thursday, December 17, 2026."
    )
