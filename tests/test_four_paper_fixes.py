"""Reproduce the deployed walkthrough findings with real synthetic PDFs and no API calls."""

import json
from datetime import UTC, date, datetime, time
from pathlib import Path

import pytest
from icalendar import Calendar
from sqlmodel import select

from app.extraction.schema import (
    ExtractedFollowUp,
    ExtractedProfile,
    ExtractedWarningSign,
    MedStatus,
)
from app.ingestion.pdf_reader import read_pdf
from app.memory.visit_prep import build_visit_prep
from app.models import DocumentPage, ProfileChange, ProfileItem, ProfileVersion
from app.qa.excerpts import instruction_sentences
from app.summary.calendar_export import build_ics
from app.summary.choices import Plan
from app.summary.original_medicines import instruction_rows, original_instructions
from app.summary.original_visits import original_visits
from app.summary.plan import PlanError, PlanIn, validate_plan
from app.summary.profile import load_confirmed_profile
from app.summary.schedule import build_schedule, parse_follow_up_time
from app.summary.summary import build_summary
from tests.documents.test_upload_api import decide_all, owner, upload
from tests.samples import medicine
from tests.summary.helpers import confirmed, with_medicine
from ui.api_client import Draft, Schedule, Summary
from ui.content import medicine_facts, visit_start_state, week_days

ROOT = Path(__file__).resolve().parents[1] / "data/synthetic"
TODAY = date(2026, 10, 15)


def sample(number):
    return (ROOT / f"patient{number}_discharge_summary.pdf").read_bytes()


def profile(number):
    # These are hand-checked extraction fixtures, not new model results.
    rows = {
        2: [
            ("rivaroxaban", "10 mg", "once a day in the evening", "NEW", False),
            ("oxycodone", "5 mg", "every 6 hours only as needed for severe pain", "NEW", True),
            ("acetaminophen", "500 mg", "every 8 hours", "NEW", False),
            ("docusate sodium", "100 mg", "twice a day while taking oxycodone", "NEW", False),
            ("metformin", "500 mg", "twice a day with breakfast and dinner", "CONTINUED", False),
            ("meloxicam", "15 mg", None, "STOPPED", False),
        ],
        3: [
            ("Furosemide", "40 mg", "once daily in the morning", "NOT_STATED", False),
            ("Carvedilol", "6.25 mg", "twice daily with food", "NEW", False),
            ("Atorvastatin", "20 mg", "once daily at bedtime", "NOT_STATED", False),
        ],
        4: [
            ("Prednisone", "40 mg", "daily for 5 more days", "NOT_STATED", False),
            ("Azithromycin", "250 mg", "daily for 3 more days", "NOT_STATED", False),
            ("Albuterol HFA", "90 mcg", "every 4 hours as needed", "NOT_STATED", True),
            ("Tiotropium", "18 mcg", "daily", "NOT_STATED", False),
            ("Atorvastatin", "40 mg", "at bedtime", "NOT_STATED", False),
            ("Lisinopril", "10 mg", "daily", "PAUSED", False),
        ],
    }[number]
    pages = read_pdf(sample(number), max_pages=30)
    # Source quotes are real short anchors; the display reader must recover the rest from
    # the original section, not trust an abbreviated or fabricated extraction quotation.
    medicines = [
        medicine(name, [], strength, frequency, MedStatus(status), name, as_needed=needed)
        for name, strength, frequency, status, needed in rows
    ]
    if number == 2:
        visits = [
            (
                "Physical therapy",
                "October 16, 2026",
                "Physical therapy begins October 16, 2026, three times a week.",
            ),
            (
                "Wound and staple check",
                "October 28, 2026 at 9 a.m.",
                "He will be seen by Dr. K. Osei on October 28,",
            ),
            (
                "Primary care",
                "within two weeks",
                "He should see his primary care provider within 2",
            ),
        ]
    elif number == 3:
        visits = [("cardiology clinic", "in 1 week", "See the cardiology clinic in 1 week.")]
    else:
        visits = [
            ("Pulm clinic", "03/18/2026 @ 1400", "Pulm clinic, Dr. A. Reyes, 03/18/2026 @ 1400"),
            ("PCP", "within 1 wk - pt to call to schedule", "PCP Dr. L. Brandt within 1 wk"),
        ]
    # P2 capitalization/wording is taken from the PDF in the test below if its prefix differs.
    follow_ups = [
        ExtractedFollowUp(
            what=what, when=when, with_whom=None, source_quote=quote, source_page=len(pages)
        )
        for what, when, quote in visits
    ]
    return ExtractedProfile(
        discharge_date={2: "2026-10-14", 3: "2026-10-20", 4: "2026-10-09"}[number],
        medicines=medicines,
        follow_ups=follow_ups,
        warning_signs=[],
        care_team=[],
        diet_limits=[],
        allergies=[],
        pending_results=[],
        alerts=[],
    )


@pytest.fixture(params=[2, 3, 4])
def paper(request, client, provider, llm):
    number = request.param
    patient = owner(client, provider)
    extracted = profile(number)
    llm.queue_extraction(extracted)
    assert upload(client, patient, sample(number)).status_code == 202
    draft = client.get(f"/patients/{patient}/extraction").json()
    decisions = decide_all(draft)
    decisions["acknowledged_missed_lines"] = True
    assert client.put(f"/patients/{patient}/profile", json=decisions).status_code == 200
    return number, patient, draft


def test_all_medicine_cards_and_drafts_recover_complete_original_instructions(paper, client, llm):
    number, patient, draft = paper
    before = len(llm.calls)
    body = client.get(f"/patients/{patient}/summary").json()
    cards = Summary.model_validate(body).medicines
    assert len(cards) == {2: 6, 3: 3, 4: 6}[number]
    assert all(card.instruction_quote for card in cards)
    draft_items = [i for i in Draft.model_validate(draft).items if i.section == "medicines"]
    assert all(item.instruction_quote for item in draft_items)
    assert "Hospital course" not in str(cards) and "Billing" not in str(cards)
    if number == 2:
        acet = next(c for c in cards if c.name == "acetaminophen")
        assert acet.dose == "500 mg"
        assert "two tablets (1,000 mg)" in acet.instruction_quote
        assert "3,000 mg in 24 hours" in acet.instruction_quote
        doc = next(c for c in cards if c.name == "docusate sodium")
        assert "while taking oxycodone" in doc.instruction_quote
    if number == 4:
        assert (
            "2 puffs q4h PRN"
            in next(c for c in cards if c.name == "Albuterol HFA").instruction_quote
        )
        assert (
            "HOLD until seen by PCP"
            in next(c for c in cards if c.name == "Lisinopril").instruction_quote
        )
    assert medicine_facts({"dose": "500 mg", "frequency": "every 8 hours"})[0][0] == "Strength"
    assert len(llm.calls) == before


def test_calendar_and_visible_schedule_preserve_full_instructions(paper, client, llm):
    number, patient, _ = paper
    before = len(llm.calls)
    schedule = Schedule.model_validate(client.get(f"/patients/{patient}/schedule").json())
    detailed = client.get(f"/patients/{patient}/schedule.ics?titles=detailed")
    assert detailed.status_code == 200
    events = Calendar.from_ical(detailed.content).walk("VEVENT")
    if number == 3:
        assert any("with food" in str(e.get("description")) for e in events)
        assert "with food" in str(week_days(schedule, TODAY))
    if number == 2:
        assert not any(m.name == "acetaminophen" for d in schedule.daily for m in d.medicines)
        acet = next(m for m in schedule.needs_timing if m.name == "acetaminophen")
        assert acet.times_needed == 3 and "every 8 hours" in acet.timing_note
    private = client.get(f"/patients/{patient}/schedule.ics").text.lower()
    for name in ("carvedilol", "acetaminophen", "lisinopril"):
        assert name not in private
    assert len(llm.calls) == before


def test_original_instructions_cannot_borrow_a_different_patients_pages(paper, db):
    _, patient, _ = paper
    version = db.exec(select(ProfileVersion).where(ProfileVersion.patient_id == patient)).one()
    for page in db.exec(select(DocumentPage).where(DocumentPage.patient_id == patient)).all():
        page.patient_id = "someone-else"
        db.add(page)
    db.commit()
    assert original_instructions(db, version) == {}


def test_an_edited_medicine_does_not_restore_old_paper_details(paper, db):
    _, patient, _ = paper
    version = db.exec(select(ProfileVersion).where(ProfileVersion.patient_id == patient)).one()
    item = db.exec(
        select(ProfileItem).where(
            ProfileItem.patient_id == patient, ProfileItem.section == "medicines"
        )
    ).first()
    data = json.loads(item.data)
    db.add(
        ProfileChange(
            patient_id=patient,
            profile_version_id=version.id,
            item_id=item.id,
            section="medicines",
            before_data=item.data,
            after_data=json.dumps({**data, "dose": "99 mg"}),
        )
    )
    db.commit()
    assert item.id not in original_instructions(db, version)


@pytest.mark.parametrize(
    "hours,times", [(8, ["00:00", "08:00", "16:00"]), (12, ["07:30", "19:30"])]
)
def test_explicit_intervals_require_even_spacing_including_overnight(hours, times):
    p = with_medicine(f"every {hours} hours")
    assert build_schedule(p).daily == []
    valid = validate_plan(
        p, PlanIn(medicines=[{"item_id": "med-0", "times": times}], visits=[]), today=TODAY
    )
    assert [d.time for d in build_schedule(p, valid).daily] == times
    bad = times.copy()
    bad[-1] = "23:30"
    with pytest.raises(PlanError, match="evenly spaced"):
        validate_plan(
            p, PlanIn(medicines=[{"item_id": "med-0", "times": bad}], visits=[]), today=TODAY
        )
    # Existing saved defaults must not silently keep exporting the incorrect spacing.
    old = build_schedule(p, Plan(medicines={"med-0": bad}))
    assert old.daily == [] and old.needs_timing[0].timing_note


@pytest.mark.parametrize(
    "text,expected",
    [
        ("03/18/2026 @ 1400", time(14)),
        ("@ 14:30", time(14, 30)),
        ("at 10:30 a.m.", time(10, 30)),
        ("@ 2460", None),
        ("@ 1400 to @ 1600", None),
    ],
)
def test_visit_clock_formats_never_pick_a_time_from_a_window(text, expected):
    assert parse_follow_up_time(text) == expected


def test_patient4_date_conflict_is_visible_and_never_exported_as_a_booking():
    p = confirmed(follow_ups=profile(4).follow_ups, discharge_date=date(2026, 10, 9))
    schedule = build_schedule(p)
    visit = schedule.follow_ups[0]
    assert visit.papers_time == "14:00" and visit.review_note
    assert visit.date is None and not visit.in_calendar
    summary = build_summary(p)
    assert any(s.key == "visit_dates_need_checking" for s in summary.sections)
    ui_schedule = Schedule.model_validate_json(schedule.model_dump_json())
    assert visit_start_state(ui_schedule.follow_ups[0])["status"] == "NOT_BOOKED"
    calendar = Calendar.from_ical(
        build_ics(schedule, "synthetic", today=TODAY, now=datetime(2026, 10, 15, tzinfo=UTC))
    )
    assert not any(e.decoded("dtstart") == date(2026, 3, 18) for e in calendar.walk("VEVENT"))


def test_urgent_paper_destination_is_not_rewritten_as_a_911_quote():
    quote = (
        "Return to ED or seek immediate medical attention for worsening SOB, "
        "chest pain, fever > 101 F."
    )
    p = confirmed(
        warning_signs=[
            ExtractedWarningSign(
                text="fever > 101 F", tier="CALL_911", source_quote=quote, source_page=1
            )
        ]
    )
    sections = {s.key: s for s in build_summary(p).sections}
    assert "call_911" not in sections
    assert quote in sections["urgent_original"].lines[0].text
    assert "papers say to call 911" not in str(sections)


def test_a_symptom_only_quote_does_not_prove_the_papers_say_911():
    p = confirmed(
        warning_signs=[
            ExtractedWarningSign(
                text="fever", tier="CALL_911", source_quote="fever > 101 F", source_page=1
            )
        ]
    )
    sections = {s.key: s for s in build_summary(p).sections}
    assert "call_911" not in sections
    assert "fever > 101 F" in sections["urgent_original"].lines[0].text


def test_two_topic_excerpt_keeps_each_full_condition_but_not_unrelated_instructions():
    paragraph = (
        "He should not take ibuprofen (Advil), naproxen or aspirin while on rivaroxaban "
        "unless his surgeon says so. "
        "He should not drive or drink alcohol while taking oxycodone. "
        "Keep the dressing clean, dry and covered for 5 days after surgery, "
        "and shower only after day 5."
    )
    narrowed = instruction_sentences("Can I take Advil and shower?", paragraph, "Instructions")
    assert "unless his surgeon says so." in narrowed and "only after day 5." in narrowed
    assert "drink alcohol" not in narrowed
    assert (
        instruction_sentences(
            "Can I shower?", paragraph + " Do this only with help.", "Instructions"
        )
        == paragraph + " Do this only with help."
    )
    assert instruction_sentences("Advil and shower?", paragraph, "Medicines") == paragraph


def test_a_missing_table_row_cannot_be_absorbed_by_a_neighbour():
    text = (
        "Your medicine list\nOne 10 mg Take one tablet NEW\n"
        "Unknown 20 mg Take two NEW\n\nInstructions\n"
    )
    m = medicine("One", [], "10 mg", "daily", MedStatus.NEW, "One")
    assert instruction_rows(text, {"one": m}) == {}


def test_visits_are_complete_and_each_shared_paragraph_is_shown_once(paper, db):
    number, patient, _ = paper
    p = load_confirmed_profile(db, patient)
    rows = original_visits(db, patient, p)
    if number == 4:
        assert len(rows) == 2
        assert "PFTs)" in rows[0].text and "call to schedule" in rows[1].text
        assert "Contacts" not in str(rows) and "Sputum" not in str(rows)
        assert "no exact appointment date" in rows[1].clarification
    elif number == 3:
        assert len(rows) == 1 and "in 1 week" in rows[0].text
    else:
        assert len(rows) == 3
        prep = build_visit_prep(db, patient, p)
        assert len(prep.paper_visits) == 1
        text = prep.paper_visits[0].text
        assert "October 16" in text and "staple removal" in text and "within 2" in text
        assert "Electronically signed" not in text
        assert not any("could not be matched" in n for n in prep.review_notices)
