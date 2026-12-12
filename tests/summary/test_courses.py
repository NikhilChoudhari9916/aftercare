"""Finished courses and courses with a length but no last day (ADR-0054)."""

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from icalendar import Calendar

from app.extraction.schema import MedStatus
from app.summary.calendar_export import build_ics
from app.summary.courses import course_state, has_length_without_last_day, parse_last_day
from app.summary.schedule import build_schedule
from app.summary.summary import build_summary
from tests.auth.helpers import FakeProvider
from tests.documents.test_upload_api import decide_all, owner, upload
from tests.fakes import FakeLLM
from tests.samples import medicine, patient1_profile
from tests.summary.helpers import confirmed, with_medicine

TODAY = date(2026, 11, 29)
NOW = datetime(2026, 11, 29, 15, 0, tzinfo=UTC)


def pill(frequency="once daily in the morning", **fields):
    item = medicine("azithromycin", [], "250 mg", frequency, MedStatus.NEW, "quote")
    return item.model_copy(update=fields)


# --- the course state ---


def test_a_last_day_before_today_means_the_course_ended():
    assert course_state(pill(end_date="2026-11-21"), TODAY) == "ended"


def test_today_is_still_the_last_day_so_the_course_has_not_ended():
    assert course_state(pill(end_date="2026-11-29"), TODAY) is None


def test_a_last_day_in_the_future_is_not_ended():
    assert course_state(pill(end_date="2026-12-05"), TODAY) is None


@pytest.mark.parametrize(
    "words",
    [
        {"change_note": "4 more days"},
        {"change_note": "Take for 3 days"},
        {"frequency": "once a day for 7 days"},
        {"timing": "with breakfast for the next 2 weeks"},
        {"source_quote": "Azithromycin 250 mg NEW 3 more days"},
        {"change_note": "a 5-day course"},
        {"change_note": "x 10 days"},
    ],
)
def test_a_length_with_no_last_day_needs_one(words):
    item = pill(**words)

    assert has_length_without_last_day(item)
    assert course_state(item, TODAY) == "needs_last_day"


def test_a_length_is_not_turned_into_a_date():
    item = pill(change_note="4 more days")

    assert item.end_date is None
    assert parse_last_day(item.end_date) is None  # nothing in code invents one


@pytest.mark.parametrize(
    "words",
    [
        {"change_note": "30 day supply"},
        {"frequency": "once a day"},
        {"change_note": "Take every 3 days"},
        {"change_note": None},
    ],
)
def test_ordinary_words_are_not_a_length(words):
    assert course_state(pill(**words), TODAY) is None


def test_a_length_with_a_last_day_is_fine():
    item = pill(change_note="4 more days, last dose on November 30", end_date="2026-11-30")

    assert course_state(item, TODAY) is None


@pytest.mark.parametrize("status", [MedStatus.STOPPED, MedStatus.PAUSED])
def test_a_stopped_or_paused_medicine_is_neither_ended_nor_missing_a_day(status):
    item = pill(status=status, end_date="2026-11-21", change_note="4 more days")

    assert course_state(item, TODAY) is None
    assert course_state(item.model_copy(update={"end_date": None}), TODAY) is None


def test_an_as_needed_medicine_with_a_length_does_not_need_a_last_day():
    item = pill(as_needed=True, change_note="for 5 days")

    assert course_state(item, TODAY) is None


def test_a_bad_date_is_treated_as_no_date():
    assert course_state(pill(end_date="soon"), TODAY) is None
    assert course_state(pill(end_date="soon", change_note="for 3 days"), TODAY) == "needs_last_day"


# --- the schedule ---


def test_a_finished_course_leaves_the_daily_list_and_is_listed_as_finished():
    profile = with_medicine("once daily in the morning", end_date="2026-11-21")

    schedule = build_schedule(profile, today=TODAY)

    assert [m.name for m in schedule.finished] == ["testol"]
    assert schedule.daily == [] and schedule.plan_medicines == [] and schedule.needs_timing == []


def test_without_a_today_nothing_is_called_finished():
    profile = with_medicine("once daily in the morning", end_date="2026-11-21")

    schedule = build_schedule(profile)

    assert schedule.finished == [] and len(schedule.daily) == 1


def test_a_course_that_ends_today_or_later_stays_on_the_schedule():
    for last_day in ("2026-11-29", "2026-12-04"):
        schedule = build_schedule(
            with_medicine("once daily in the morning", end_date=last_day), today=TODAY
        )
        assert len(schedule.daily) == 1 and schedule.finished == []


def test_a_length_with_no_last_day_gets_no_doses_until_one_is_entered():
    profile = with_medicine("once daily in the morning", change_note="3 more days")

    schedule = build_schedule(profile, today=TODAY)

    assert [m.name for m in schedule.needs_last_day] == ["testol"]
    assert schedule.daily == [] and schedule.plan_medicines == []

    fixed = with_medicine(
        "once daily in the morning", change_note="3 more days", end_date="2026-12-01"
    )
    assert len(build_schedule(fixed, today=TODAY).daily) == 1


def test_medicines_with_no_course_words_are_unchanged():
    assert build_schedule(confirmed(), today=TODAY) == build_schedule(confirmed())
    assert build_schedule(confirmed(), today=TODAY).finished == []


# --- the calendar ---


def calendar_events(profile):
    ics = build_ics(build_schedule(profile, today=TODAY), "patient-1", today=TODAY, now=NOW)
    return list(Calendar.from_ical(ics).walk("VEVENT"))


def test_the_calendar_has_no_reminders_for_a_finished_course():
    profile = with_medicine("once daily in the morning", end_date="2026-11-21")

    assert calendar_events(profile) == []


def test_the_calendar_has_no_reminders_for_a_length_with_no_last_day():
    profile = with_medicine("once daily in the morning", change_note="3 more days")

    assert calendar_events(profile) == []


def test_the_calendar_runs_only_to_the_last_day_when_it_is_still_ahead():
    profile = with_medicine("once daily in the morning", end_date="2026-12-01")

    (event,) = calendar_events(profile)

    assert event["RRULE"]["COUNT"] == [3]  # Nov 29, 30 and Dec 1


# --- the summary ---


def test_the_summary_says_a_course_has_ended():
    profile = with_medicine("once daily in the morning", end_date="2026-11-21")

    summary = build_summary(profile, TODAY)

    assert summary.medicines[0].course == "ended"
    medicines = next(s for s in summary.sections if s.key == "medicines")
    assert "November 21, 2026 as the last day, and that day has passed" in medicines.lines[0].text


def test_the_summary_says_a_length_has_no_last_day():
    profile = with_medicine("once daily in the morning", change_note="3 more days")

    summary = build_summary(profile, TODAY)

    assert summary.medicines[0].course == "needs_last_day"
    medicines = next(s for s in summary.sections if s.key == "medicines")
    assert "no last day" in medicines.lines[0].text


def test_the_summary_without_a_today_is_the_same_as_before():
    profile = with_medicine("once daily in the morning", end_date="2026-11-21")

    assert build_summary(profile).medicines[0].course is None


# --- through the real routes ---


def edited_profile(**fields):
    profile = patient1_profile()
    first = profile.medicines[0].model_copy(update=fields)
    return profile.model_copy(update={"medicines": [first, *profile.medicines[1:]]})


def test_the_confirmation_draft_flags_an_ended_course_and_a_missing_last_day(
    client: TestClient, provider: FakeProvider, llm: FakeLLM
):
    patient_id = owner(client, provider)
    profile = patient1_profile()
    ended = profile.medicines[0].model_copy(update={"end_date": "2020-01-01"})
    no_day = profile.medicines[1].model_copy(update={"change_note": "for 3 more days"})
    llm.queue_extraction(profile.model_copy(update={"medicines": [ended, no_day]}))
    assert upload(client, patient_id).status_code == 202

    items = client.get(f"/patients/{patient_id}/extraction").json()["items"]

    courses = [i["course"] for i in items if i["section"] == "medicines"]
    assert courses == ["ended", "needs_last_day"]
    assert all(i["course"] is None for i in items if i["section"] != "medicines")


def test_the_schedule_and_calendar_leave_out_a_finished_course_after_confirming(
    client: TestClient, provider: FakeProvider, llm: FakeLLM
):
    patient_id = owner(client, provider)
    profile = patient1_profile()
    ended = profile.medicines[0].model_copy(update={"end_date": "2020-01-01"})
    llm.queue_extraction(profile.model_copy(update={"medicines": [ended, *profile.medicines[1:]]}))
    assert upload(client, patient_id).status_code == 202
    extraction = client.get(f"/patients/{patient_id}/extraction").json()
    decisions = {**decide_all(extraction), "acknowledged_missed_lines": True}
    assert client.put(f"/patients/{patient_id}/profile", json=decisions).status_code == 200

    schedule = client.get(f"/patients/{patient_id}/schedule").json()
    summary = client.get(f"/patients/{patient_id}/summary").json()

    assert [m["name"] for m in schedule["finished"]] == ["furosemide"]
    assert "furosemide" not in [m["name"] for slot in schedule["daily"] for m in slot["medicines"]]
    assert [m["course"] for m in summary["medicines"]][0] == "ended"
    ics = client.get(f"/patients/{patient_id}/schedule.ics").text
    assert ics.count("BEGIN:VEVENT") >= 1  # the other medicines still have reminders


# --- the course's length in days, for the patient's first day at home (ADR-0078) ---


@pytest.mark.parametrize(
    ("words", "days"),
    [
        ({"change_note": "4 more days"}, 4),
        ({"change_note": "Take for 3 days"}, 3),
        ({"frequency": "once a day for 7 days"}, 7),
        ({"timing": "with breakfast for the next 2 weeks"}, 14),
        ({"source_quote": "Prednisone 40 mg PO daily x 5 more days"}, 5),
        ({"change_note": "a 5-day course"}, 5),
        ({"change_note": "for three days"}, 3),
    ],
)
def test_a_course_reports_its_length_in_days(words, days):
    from app.summary.courses import course_days

    assert course_days(pill(**words)) == days


def test_no_length_is_given_for_a_course_with_a_last_day_or_two_different_lengths():
    from app.summary.courses import course_days

    assert course_days(pill(change_note="4 more days", end_date="2026-12-01")) is None
    assert course_days(pill(change_note="4 more days, then for 2 weeks")) is None
    assert course_days(pill()) is None
