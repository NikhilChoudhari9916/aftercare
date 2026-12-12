"""The Schedule page's week: each day at the patient's own times (the owner's calendar view)."""

from datetime import date

from ui.api_client import DoseTime, FollowUpLine, MedicineLine, Schedule
from ui.content import week_days


def medicine(name, dose, end_date=None):
    return MedicineLine(
        name=name,
        other_names=[],
        dose=dose,
        how_often="daily",
        status="CONTINUED",
        end_date=end_date,
        source_page=1,
    )


def schedule(**changes):
    morning = DoseTime(
        slot="MORNING",
        label="Morning",
        time="08:00",
        medicines=[medicine("Prednisone", "40 mg", "2026-12-14"), medicine("Lisinopril", "10 mg")],
    )
    bedtime = DoseTime(
        slot="BEDTIME", label="Bedtime", time="21:00", medicines=[medicine("Atorvastatin", "40 mg")]
    )
    visit = FollowUpLine(
        what="Pulmonary clinic",
        when="03/18/2026 @ 1400",
        with_whom=None,
        date="2026-12-15",
        time="14:00",
        in_calendar=True,
        source_page=2,
    )
    fields = {
        "version": 1,
        "daily": [bedtime, morning],
        "needs_timing": [],
        "as_needed": [],
        "stopped": [],
        "follow_ups": [visit],
        **changes,
    }
    return Schedule(**fields)


def test_seven_days_from_today_each_at_the_patients_times_in_order():
    days = week_days(schedule(), date(2026, 12, 12))

    assert [d.name for d in days][:3] == ["Saturday", "Sunday", "Monday"]
    assert days[0].today and not days[1].today and days[0].short == "Dec 12"
    first = days[0].slots
    assert [(s.label, s.time) for s in first] == [("Morning", "8:00 AM"), ("Bedtime", "9:00 PM")]
    assert first[0].medicines == ("Prednisone 40 mg", "Lisinopril 10 mg")


def test_a_course_stops_after_its_last_day():
    days = week_days(schedule(), date(2026, 12, 12))

    assert "Prednisone 40 mg" in days[2].slots[0].medicines  # Monday 14: the last day
    assert days[3].slots[0].medicines == ("Lisinopril 10 mg",)  # Tuesday 15


def test_a_visit_sits_on_its_own_day():
    days = week_days(schedule(), date(2026, 12, 12))

    assert days[3].visits == ("Pulmonary clinic, 2:00 PM",)
    assert all(not d.visits for d in days if d.day != date(2026, 12, 15))


def test_a_day_with_nothing_at_a_set_time_has_no_slots():
    days = week_days(schedule(daily=[]), date(2026, 12, 12))

    assert all(d.slots == () for d in days)
