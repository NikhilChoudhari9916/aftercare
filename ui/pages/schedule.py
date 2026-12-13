from datetime import date

from fastapi import Request
from nicegui import ui

from ui.api_client import BackendUnavailable, MedicineLine, NotSignedIn, Schedule
from ui.backend import BACKEND_URL, backend, session_token
from ui.components.basics import button, chip, tip
from ui.components.plan_form import plan_form
from ui.components.shell import app_shell
from ui.content import (
    CALENDAR_REDOWNLOAD,
    FINISHED_NOTE,
    NEEDS_LAST_DAY_NOTE,
    NEEDS_TIMING_NOTE,
    SCHEDULE_TIP,
    WEEK_EMPTY_DAY,
    WEEK_LEAD,
    WEEK_TITLE,
    YOUR_CHANGES_LEAD,
    YOUR_CHANGES_TITLE,
    aide_banner,
    also_called,
    calendar_url,
    date_tile,
    ended_note,
    medicine_title,
    visit_when_text,
    week_days,
)
from ui.layout import show_not_confirmed, show_server_down, signed_in_member


@ui.page("/schedule")
async def schedule_page(request: Request, patient: str | None = None) -> None:
    found = await signed_in_member(request, patient)
    if found is None:
        return
    me, patient = found
    is_aide = patient.role == "AIDE"
    try:
        schedule = await backend.get_schedule(session_token(request), patient.id)
    except NotSignedIn:
        ui.navigate.to("/")
        return
    except BackendUnavailable:
        show_server_down()
        return
    if schedule is None:
        show_not_confirmed(me, patient, "/schedule")
        return

    with app_shell(me, wide=True, active="/schedule"):
        with ui.element("div").classes("flex flex-wrap justify-between items-end gap-4"):
            with ui.column().classes("gap-2"):
                ui.label(
                    f"{patient.owner_name}'s medicine schedule" if is_aide else "Your schedule"
                ).classes("ac-title")
                ui.label(
                    "From the papers you confirmed, at the times chosen for each part of the day."
                ).classes("ac-lead")
        if is_aide:
            tip(aide_banner(patient.owner_name))
        show_schedule(schedule)
        if patient.role == "OWNER" and not schedule.review_notices:
            tip(SCHEDULE_TIP)
            plan_form(schedule, patient.id, session_token(request))
        elif not schedule.review_notices and not is_aide:
            tip("The patient chooses the reminder times and what to do about each visit.")
        if not schedule.review_notices and not is_aide:
            calendar_card(patient.id)
        if schedule.edit_notes and not is_aide:
            _your_changes(schedule.edit_notes)


def _your_changes(notes: list[str]) -> None:
    """The patient's own changes, last and calm: they are used above, not waiting for review."""
    with ui.column().classes("ac-card fade-up gap-2"):
        ui.label(YOUR_CHANGES_TITLE).classes("ac-h2")
        ui.label(YOUR_CHANGES_LEAD).classes("ac-soft")
        for note in notes:
            ui.label(note).classes("ac-small")


def _other_row(line: MedicineLine, kind: str, words: str, detail: str | None) -> None:
    with ui.element("div").classes("ac-list-row"):
        with ui.column().classes("gap-0").style("min-width:0"):
            name = ui.label(medicine_title(line.name, line.dose)).classes("font-semibold")
            if kind == "STOPPED":
                name.style("text-decoration:line-through")
            for text in filter(
                None,
                (line.instruction_quote, line.timing_note, detail, also_called(line.other_names)),
            ):
                ui.label(text).classes("ac-small")
            ui.label(f"From your papers, page {line.source_page}").classes("ac-small")
        chip(words, kind)


def _visit_card(visit) -> None:
    tile = date_tile(visit.date or visit.papers_date)
    with ui.element("div").classes("ac-rail-card is-row"):
        with ui.element("div").classes("ac-date-tile" + ("" if tile else " is-unknown")):
            if tile:
                ui.label(tile[0]).classes("ac-date-tile-month")
                ui.label(tile[1]).classes("ac-date-tile-day")
            else:
                ui.label("?").classes("ac-date-tile-day")
        with ui.column().classes("gap-1").style("min-width:0;flex:1"):
            with ui.row().classes("w-full items-start justify-between no-wrap gap-3"):
                ui.label(visit.what).classes("font-semibold").style("overflow-wrap:anywhere")
                if visit.status == "NOT_BOOKED":
                    chip("Not booked yet", "CHANGED")
                elif visit.in_calendar:
                    chip("In your calendar", "NEW")
                else:
                    chip("Add this one yourself", "CHANGED")
            ui.label(visit_when_text(visit)).classes("ac-small")
            if visit.review_note:
                ui.label(visit.review_note).classes("ac-note")
            ui.label(
                "Your choice" if visit.chosen else f"From your papers, page {visit.source_page}"
            ).classes("ac-small")


def _week(schedule: Schedule) -> None:
    """This week, day by day, at the patient's own times: one calm card per day."""
    with (
        ui.element("section")
        .classes("flex flex-col gap-3 w-full")
        .props(f'aria-label="{WEEK_TITLE}"')
    ):
        ui.label(WEEK_TITLE).classes("ac-eyebrow")
        ui.label(WEEK_LEAD).classes("ac-soft")
        with ui.element("div").classes("ac-week"):
            for day in week_days(schedule, date.today()):
                with ui.element("div").classes("ac-week-day" + (" is-today" if day.today else "")):
                    with ui.element("div").classes("ac-week-head"):
                        ui.label("Today" if day.today else day.name).classes("ac-week-name")
                        ui.label(day.short).classes("ac-week-date")
                    for slot in day.slots:
                        with ui.element("div").classes("ac-week-slot"):
                            ui.label(f"{slot.label} · {slot.time}").classes("ac-week-time")
                            for name in slot.medicines:
                                ui.label(name)
                    for visit in day.visits:
                        ui.label(visit).classes("ac-week-visit")
                    if not day.slots and not day.visits:
                        ui.label(WEEK_EMPTY_DAY).classes("ac-week-empty")


def show_schedule(schedule: Schedule) -> None:
    for notice in schedule.review_notices:
        ui.label(notice).classes("ac-note whitespace-pre-wrap")
    if schedule.daily or any(v.date for v in schedule.follow_ups):
        # The week shows every daily dose at its time, day by day, so it replaces the strip.
        _week(schedule)
    if not schedule.daily:
        with (
            ui.element("section")
            .classes("flex flex-col gap-3 w-full")
            .props('aria-label="Every day"')
        ):
            ui.label("Every day").classes("ac-eyebrow")
            ui.label("No daily reminder times yet.").classes("ac-soft")

    others = [
        *(
            (line, "NOT_STATED", "Needs a time", NEEDS_TIMING_NOTE)
            for line in schedule.needs_timing
        ),
        *(
            (line, "AS_NEEDED", "Only when needed", line.how_often or None)
            for line in schedule.as_needed
        ),
        *(
            (line, "CHANGED", "Needs a last day", NEEDS_LAST_DAY_NOTE)
            for line in schedule.needs_last_day
        ),
        *(
            (
                line,
                "PAUSED",
                "Paused",
                "Your papers say to hold this for now. Ask your care team "
                "or your pharmacist before you start it again.",
            )
            for line in schedule.paused
        ),
        *(
            (line, "STOPPED", "Stopped", "Your papers say to stop taking it.")
            for line in schedule.stopped
        ),
        *(
            (line, "NOT_STATED", "Finished", ended_note(line.end_date) or FINISHED_NOTE)
            for line in schedule.finished
        ),
    ]
    with ui.element("div").classes("flex flex-wrap w-full").style("gap:40px"):
        if others:
            with (
                ui.element("section")
                .classes("flex flex-col gap-2")
                .style("flex:1 1 400px;min-width:0")
                .props('aria-label="Not every day"')
            ):
                ui.label("Not every day").classes("ac-eyebrow")
                with ui.element("div").classes("ac-list-rows"):
                    for line, kind, words, detail in others:
                        _other_row(line, kind, words, detail)
        if schedule.follow_ups:
            with (
                ui.element("section")
                .classes("flex flex-col gap-3")
                .style("flex:1 1 400px;min-width:0")
                .props('aria-label="Visits"')
            ):
                ui.label("Visits").classes("ac-eyebrow")
                for visit in schedule.follow_ups:
                    _visit_card(visit)


def calendar_card(patient_id: str) -> None:
    with ui.element("section").classes(
        "ac-dashed flex flex-wrap items-center justify-between gap-4 w-full"
    ):
        with ui.column().classes("gap-1").style("max-width:560px"):
            ui.label("Add reminders to your phone's calendar").classes("font-semibold")
            ui.label(
                "The file works with Google, Apple and Outlook calendars. It makes reminders for "
                "the next 30 days, in your own time zone. Titles are private, like “Evening "
                "medicines”."
            ).classes("ac-small")
            ui.label(CALENDAR_REDOWNLOAD).classes("ac-small")
        with ui.column().classes("gap-2"):
            button("Download calendar file", href=calendar_url(BACKEND_URL, patient_id), fit=True)
            button(
                "Download with medicine names",
                kind="soft",
                href=calendar_url(BACKEND_URL, patient_id, "detailed"),
                fit=True,
            )
