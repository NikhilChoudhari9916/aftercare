"""The plain-text helpers behind the Ask workspace and its Today rail (ADR-0068)."""

from datetime import date
from types import SimpleNamespace

import pytest

from ui.api_client import Citation
from ui.content import (
    ASK_EXAMPLES,
    ASK_TOPICS,
    DIET_QUESTION,
    LOCALIZE_TIMES_JS,
    answer_html,
    ask_greeting,
    asks_what_to_take_when,
    care_team_contacts,
    citation_kinds,
    citation_labels,
    date_tile,
    dose_marks,
    found_sentence,
    local_clock,
    local_day_and_time,
    local_time_html,
    next_visit,
    papers_chip_text,
    reply_kind,
    setup_stage,
    spoken_text,
    tel_href,
    timeline_share,
    warning_lines,
)

PAPER = Citation(id="D1", kind="paper", page=2, label="From your papers, page 2")
LABEL = Citation(id="L1", kind="label", label="From the drug label")


# --- replies ---


@pytest.mark.parametrize(
    ("outcome", "tier", "kind"),
    [
        ("emergency", 1, "emergency"),
        ("fallback", 2, "gap"),
        ("out_of_scope", 3, "gap"),
        ("conflict", 3, "gap"),
        ("answered", 2, "care_team"),
        ("answered", 3, "answer"),
        ("redirect", 3, "answer"),
    ],
)
def test_each_outcome_gets_its_own_frame(outcome, tier, kind):
    assert reply_kind(outcome, tier) == kind


def test_a_papers_tag_can_open_the_page_and_a_label_tag_looks_different():
    html = answer_html(
        "Take it. [D1] In general it lowers blood pressure. [L1]",
        citation_labels([PAPER, LABEL]),
        citation_kinds([PAPER, LABEL]),
    )

    assert 'class="ac-cite" role="button" tabindex="0" data-cite="D1"' in html
    assert '<span class="ac-cite-label">From the drug label</span>' in html
    assert 'data-cite="L1"' not in html  # a label is never presented as the papers


def test_general_guidance_and_term_tags_never_look_like_the_papers():
    # ADR-0073: a diet guidance source, like a label or a term definition, is outlined.
    html = answer_html(
        "Include vegetables. [G1] Your papers say X. [D1] It means Y. [T1]",
        {"G1": "General guidance: MyPlate", "D1": "From your papers, page 1", "T1": "MedlinePlus"},
        {"G1": "guidance", "D1": "paper", "T1": "term"},
    )

    assert '<span class="ac-cite-label">General guidance: MyPlate</span>' in html
    assert '<span class="ac-cite-label">MedlinePlus</span>' in html
    assert 'data-cite="G1"' not in html and 'data-cite="T1"' not in html
    assert 'data-cite="D1"' in html


def test_an_ask_link_may_only_send_a_fixed_question():
    assert ASK_TOPICS == {"diet": DIET_QUESTION}


def test_a_label_with_markup_stays_text_inside_a_clickable_tag():
    html = answer_html("Take it. [D1]", {"D1": '"><img src=x onerror=alert(1)>'}, {"D1": "paper"})

    assert "<img" not in html
    assert "&lt;img" in html


def test_read_aloud_hears_words_not_tags_or_marks():
    assert spoken_text("Take **40 mg** [D1]\n in the morning. [L2]") == "Take 40 mg in the morning."


@pytest.mark.parametrize(
    "question",
    [
        "What do I take at 6pm?",
        "what should I take today",
        "What do I take tonight?",
        "Which pills do I take in the morning?",
        "what's due at 8:30 am",
        "What do I have at bedtime?",
    ],
)
def test_a_what_to_take_when_question_is_recognized(question):
    assert asks_what_to_take_when(question)


@pytest.mark.parametrize(
    "question", ["What is furosemide for?", "Can I take Advil?", "When is my next visit?"]
)
def test_other_questions_are_not_time_questions(question):
    assert not asks_what_to_take_when(question)


def test_the_suggested_questions_match_the_mockup():
    assert ASK_EXAMPLES == (
        "What do I take today?",
        "What is each of my medicines for?",
        "Which medicine is new?",
        "When is my next visit?",
    )


def test_the_greeting_uses_the_first_name_or_none():
    assert ask_greeting("Alex Rivera") == "Hi Alex, what would you like to know?"
    assert ask_greeting("  ") == "What would you like to know?"


def test_the_papers_chip_names_the_confirmed_day():
    assert papers_chip_text("2026-12-01T15:30:00+00:00") == "Using the papers you confirmed · Dec 1"
    assert papers_chip_text(None) == "Using the papers you confirmed"


# --- the Today rail ---


def _report(item_id, moment, status="TAKEN", entry_id="e"):
    return SimpleNamespace(
        id=entry_id, medicine_item_id=item_id, occurred_at=moment, dose_status=status
    )


def _slot(time, *item_ids):
    return SimpleNamespace(
        time=time, medicines=[SimpleNamespace(item_id=item_id) for item_id in item_ids]
    )


def test_todays_reports_fill_a_twice_daily_medicines_slots_in_time_order():
    daily = [_slot("08:00", "a", "b"), _slot("20:00", "a")]
    doses = [
        _report("a", "2026-12-09T13:05:00Z", entry_id="morning"),  # 8:05 AM in New York
        _report("a", "2026-12-10T01:10:00Z", entry_id="evening"),  # 8:10 PM the same local day
        _report("b", "2026-12-08T13:00:00Z", entry_id="yesterday"),
    ]

    marks = dose_marks(daily, doses, date(2026, 12, 9), offset_minutes=300)

    assert marks[(0, "a")].id == "morning"
    assert marks[(1, "a")].id == "evening"
    assert (0, "b") not in marks  # yesterday's report does not count today


def test_local_times_follow_the_browser_not_utc():
    assert local_clock("2026-12-09T21:07:00Z", 300) == "4:07 PM"
    assert local_day_and_time("2026-12-10T03:00:00+00:00", 300) == "Dec 9, 2026 at 10:00 PM"


@pytest.mark.parametrize(
    ("hhmm", "share"), [("06:00", 0.0), ("15:00", 0.5), ("24:00", 1.0), ("05:59", None)]
)
def test_a_time_is_placed_on_the_6am_to_midnight_line(hhmm, share):
    assert timeline_share(hhmm) == share


def _visit(when=None, papers=None):
    return SimpleNamespace(date=when, papers_date=papers)


def test_the_next_visit_is_the_nearest_one_still_to_come():
    later, sooner = _visit("2026-12-20"), _visit(papers="2026-12-15")

    assert next_visit([later, sooner], date(2026, 12, 10)) == (sooner, False)


def test_a_visit_with_no_date_comes_before_a_passed_one():
    undated, passed = _visit(), _visit("2026-10-20")

    assert next_visit([passed, undated], date(2026, 12, 10)) == (undated, False)


def test_only_passed_visits_show_the_latest_as_passed_never_no_visits():
    old, older = _visit("2026-10-20"), _visit("2026-09-01")

    assert next_visit([older, old], date(2026, 12, 10)) == (old, True)
    assert next_visit([], date(2026, 12, 10)) == (None, False)


def test_a_visit_date_tile():
    assert date_tile("2026-12-15") == ("DEC", "15")
    assert date_tile(None) is None
    assert date_tile("soon") is None


def _summary(**sections):
    return SimpleNamespace(
        sections=[
            SimpleNamespace(key=key, lines=[SimpleNamespace(text=text) for text in texts])
            for key, texts in sections.items()
        ]
    )


def test_the_911_signs_are_the_papers_own_words_without_the_sentence_around_them():
    summary = _summary(call_911=["Your papers say to call 911 for: chest pain or pressure."])

    assert warning_lines(summary) == ["Chest pain or pressure"]


def test_care_team_contacts_are_read_back_from_the_summary_lines():
    summary = _summary(
        care_team=[
            "Maple Grove Heart Clinic: (555) 010-0142 (Mon to Fri, 8 AM to 5 PM).",
            "Nurse line: 555-010-0199.",
        ]
    )

    first, second = care_team_contacts(summary)

    assert (first.name, first.phone, first.hours) == (
        "Maple Grove Heart Clinic",
        "(555) 010-0142",
        "Mon to Fri, 8 AM to 5 PM",
    )
    assert (second.name, second.phone, second.hours) == ("Nurse line", "555-010-0199", None)


def test_a_phone_link_keeps_only_digits_and_plus():
    assert tel_href("(555) 010-0142") == "tel:5550100142"
    assert tel_href("+1 617 555 0100 or 555-0101") == "tel:+16175550100"
    assert tel_href("ask at the desk") is None


# --- setup ---


def test_the_setup_stage_follows_upload_and_confirmation():
    assert setup_stage(False, None) == 0
    assert setup_stage(False, "DRAFT") == 1
    assert setup_stage(True, "CONFIRMED") == 2


def test_the_found_sentence_counts_what_the_papers_gave():
    items = [SimpleNamespace(section=s) for s in ["medicines"] * 7 + ["warning_signs"] * 4]
    items += [SimpleNamespace(section="care_team"), SimpleNamespace(section="follow_ups")]

    assert found_sentence(items) == (
        "We found 7 medicines, 4 warning signs, 1 phone number and 1 visit in your papers."
    )
    assert found_sentence([]) == "We read your papers."


# --- local times on Visit prep ---


def test_a_report_time_is_marked_for_the_browser_and_reads_as_utc_until_then():
    html = local_time_html("2026-12-09T21:07:00Z")

    assert html == (
        '<time data-local datetime="2026-12-09T21:07:00+00:00">Dec 9, 2026 at 9:07 PM UTC</time>'
    )
    assert "time[data-local]" in LOCALIZE_TIMES_JS


def test_a_bad_time_is_escaped_text_not_markup():
    assert local_time_html('2026"><script>') == "2026&quot;&gt;&lt;script&gt;"


def test_the_agent_trail_reads_as_steps():
    from ui.content import agent_trail_text

    assert agent_trail_text(["Safety check", "Planner", "Medication agent"]) == (
        "Safety check → Planner → Medication agent"
    )
    assert agent_trail_text([]) == ""


def test_the_glance_heading_counts_medicines_and_changes():
    from ui.content import glance_heading

    assert glance_heading(8, 3) == "Your papers at a glance · 8 medicines · 3 changed"
    assert glance_heading(1, 0) == "Your papers at a glance · 1 medicine"


def test_an_official_page_tag_is_its_link_opened_in_a_new_tab():
    html = answer_html(
        "Eat smaller meals. [W1] Your papers say X. [D1]",
        {"W1": "Living With COPD", "D1": "From your papers, page 1"},
        {"W1": "web", "D1": "paper"},
        {"W1": "https://www.nhlbi.nih.gov/health/copd/living-with"},
    )

    assert (
        '<a class="ac-cite-label" href="https://www.nhlbi.nih.gov/health/copd/living-with" '
        'target="_blank" rel="noopener noreferrer">Living With COPD ↗</a>'
    ) in html
    # Anything but an https link stays a plain tag.
    plain = answer_html("Eat. [W1]", {"W1": "Page"}, {"W1": "web"}, {"W1": "javascript:x"})
    assert "<a " not in plain and '<span class="ac-cite-label">Page</span>' in plain


def test_the_diet_answer_is_pointers_in_a_green_box_with_sources_at_the_bottom():
    from ui.content import diet_answer_html

    text = (
        'Your papers list: "Acute heart failure." [D1]\n'
        "Limit sodium to less than 2,000 mg per day. [D2]\n"
        "- Include vegetables such as broccoli. [W1]\n"
        "- Include fish high in omega-3. [W1]\n"
        "- Ask your care team first about foods high in potassium. [G1][D9]\n\n"
        "This is general guidance, not from your papers."
    )
    labels = {
        "D1": "From your papers, page 1",
        "D2": "From your papers, page 2",
        "W1": "Heart-Healthy Foods",
        "G1": "Diet caution",
    }
    kinds = {"D1": "paper", "D2": "paper", "W1": "web", "G1": "guidance"}
    urls = {"W1": "https://www.nhlbi.nih.gov/health/heart-healthy-living/healthy-foods"}

    html = diet_answer_html(text, labels, kinds, urls)

    assert html.startswith('<div class="ac-diet-box">')
    assert '<p class="ac-diet-lead">Your papers list: &quot;Acute heart failure.&quot;' in html
    # Every suggestion is a pointer; sources appear once each, numbered, at the bottom.
    assert html.count("<li>") == 4 + 4
    assert html.count("Heart-Healthy Foods") == 1
    assert 'href="https://www.nhlbi.nih.gov/health/heart-healthy-living/healthy-foods"' in html
    assert 'target="_blank" rel="noopener noreferrer"' in html
    assert html.index("ac-diet-list") < html.index("ac-diet-sources")
    # No bare source code reaches the patient, and an unknown tag is dropped.
    assert "[W1]" not in html and "[D9]" not in html
    assert "This is general guidance" in html
