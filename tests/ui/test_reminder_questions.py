"""Reminder times asked as one question for each part of the day (ADR-0057)."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.summary.reminder_time import SLOT_WINDOWS as SERVER_WINDOWS
from app.summary.schedule import SLOT_TIMES
from tests.ui.test_api_client import TOKEN, client_with
from ui.api_client import BackendUnavailable, NotSignedIn, Rejected
from ui.content import (
    SLOT_WINDOWS,
    SUGGESTED_SLOT,
    dose_groups,
    medicine_times_from_choices,
    time_options,
    time_question,
)


def line(item_id, name, suggested, times=None, dose="10 mg"):
    return SimpleNamespace(
        item_id=item_id,
        name=name,
        dose=dose,
        suggested_times=suggested,
        times=suggested if times is None else times,
        times_needed=len(suggested) or None,
    )


# --- the dropdown and the question ---


def test_the_morning_dropdown_runs_in_half_hours_with_plain_labels():
    options = time_options("MORNING")

    assert list(options)[:3] == ["05:00", "05:30", "06:00"]
    assert list(options)[-1] == "11:30"
    assert options["08:00"] == "8:00 AM" and options["11:30"] == "11:30 AM"
    assert time_options("BEDTIME")["23:30"] == "11:30 PM"


def test_the_question_names_the_part_of_the_day():
    assert time_question("EVENING") == (
        "When do you usually take your evening medicines, so I can set your reminders?"
    )


def test_the_page_and_the_server_agree_on_the_windows_and_the_suggested_times():
    assert {slot.value: window for slot, window in SERVER_WINDOWS.items()} == SLOT_WINDOWS
    assert {t.strftime("%H:%M"): slot.value for slot, t in SLOT_TIMES.items()} == SUGGESTED_SLOT


# --- grouping medicines by part of the day ---


def test_medicines_are_grouped_by_the_part_of_the_day_and_listed_in_order():
    lines = [
        line("a", "furosemide", ["08:00"]),
        line("b", "metoprolol", ["18:00"]),
        line("c", "lisinopril", ["08:00"]),
        line("d", "atorvastatin", ["21:00"]),
    ]

    groups, open_lines = dose_groups(lines)

    assert [(g.slot, [s.item_id for s in g.spots]) for g in groups] == [
        ("MORNING", ["a", "c"]),
        ("EVENING", ["b"]),
        ("BEDTIME", ["d"]),
    ]
    assert open_lines == []


def test_a_medicine_taken_twice_a_day_is_in_the_morning_and_the_evening_group():
    groups, _ = dose_groups([line("a", "furosemide", ["08:00", "18:00"])])

    assert [(g.slot, g.spots[0].dose_index) for g in groups] == [("MORNING", 0), ("EVENING", 1)]


def test_a_medicine_the_papers_leave_open_gets_its_own_question_not_a_group():
    open_one = line("x", "mystery", [])
    groups, open_lines = dose_groups([line("a", "furosemide", ["08:00"]), open_one])

    assert [g.slot for g in groups] == ["MORNING"]
    assert open_lines == [open_one]


def test_the_dropdown_starts_on_the_time_most_doses_already_have():
    groups, _ = dose_groups(
        [
            line("a", "one", ["08:00"], times=["07:30"]),
            line("b", "two", ["08:00"], times=["07:30"]),
            line("c", "three", ["08:00"], times=["09:00"]),
        ]
    )
    (group,) = groups

    assert group.default == "07:30"
    third = group.spots[2]
    assert group.own_time(third) == "09:00" and group.own_time(group.spots[0]) is None


def test_with_no_earlier_choice_the_dropdown_starts_on_the_usual_time():
    (group,) = dose_groups([line("a", "one", ["13:00"])])[0]

    assert group.default == "13:00"


def test_a_time_typed_earlier_that_is_not_on_the_dropdown_is_kept_as_it_was():
    (group,) = dose_groups([line("a", "one", ["08:00"], times=["07:10"])])[0]
    spot = group.spots[0]

    assert group.default == "08:00"  # 07:10 is not on the dropdown, so it does not set the default
    assert group.own_time(spot) == "07:10"
    assert group.choices_for(spot)["07:10"] == "7:10 AM (your earlier choice)"


# --- what is saved ---


def test_the_times_to_save_follow_each_medicines_dose_order():
    lines = [
        line("a", "twice", ["08:00", "18:00"]),
        line("b", "once", ["08:00"]),
        line("c", "open", []),
    ]
    choices = {("a", 0): "07:30", ("a", 1): "19:00", ("b", 0): "07:30"}

    saved = medicine_times_from_choices(lines, choices, {"c": ["09:00", "21:00"]})

    assert saved == {"a": ["07:30", "19:00"], "b": ["07:30"], "c": ["09:00", "21:00"]}


# --- the call that reads the patient's words ---


def test_reading_a_time_from_words_sends_the_part_of_the_day_and_the_words():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"], seen["path"], seen["body"] = (
            request.method,
            request.url.path,
            json.loads(request.content),
        )
        return httpx.Response(200, json={"time": "07:30"})

    found = asyncio.run(
        client_with(handler).read_reminder_time(TOKEN, "p1", "MORNING", "around 7:30")
    )

    assert found == "07:30"
    assert (seen["method"], seen["path"]) == ("POST", "/patients/p1/reminder-time")
    assert seen["body"] == {"slot": "MORNING", "text": "around 7:30"}


def test_no_time_in_the_words_comes_back_as_none():
    client = client_with(lambda r: httpx.Response(200, json={"time": None}))

    assert asyncio.run(client.read_reminder_time(TOKEN, "p1", "MORNING", "whenever")) is None


@pytest.mark.parametrize("status", [403, 404, 422, 503])
def test_a_refused_request_becomes_a_plain_sentence(status):
    client = client_with(lambda r: httpx.Response(status, json={"detail": "Not available."}))

    with pytest.raises(Rejected):
        asyncio.run(client.read_reminder_time(TOKEN, "p1", "MORNING", "7:30"))


def test_a_missing_session_and_a_down_backend_are_handled():
    with pytest.raises(NotSignedIn):
        asyncio.run(
            client_with(lambda r: httpx.Response(401)).read_reminder_time(
                TOKEN, "p", "MORNING", "7"
            )
        )
    with pytest.raises(BackendUnavailable):
        asyncio.run(
            client_with(lambda r: httpx.Response(500)).read_reminder_time(
                TOKEN, "p", "MORNING", "7"
            )
        )
