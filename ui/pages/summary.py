from fastapi import Request
from nicegui import ui

from ui.api_client import BackendUnavailable, NotSignedIn, SummaryMedicine
from ui.backend import backend, session_token
from ui.components.basics import alert, button, chip
from ui.components.shell import app_shell
from ui.content import (
    FINISHED_NOTE,
    MISSED_SUMMARY_INTRO,
    MISSED_SUMMARY_TITLE,
    NEEDS_LAST_DAY_NOTE,
    STATUS_WORDS,
    SUMMARY_FOOD_LINK,
    WHAT_CHANGED_NONE,
    WHAT_CHANGED_TITLE,
    YOUR_CHANGES_LEAD,
    confirmed_note,
    ended_note,
    medicine_card_chip,
    missed_line_label,
    what_changed,
)
from ui.layout import show_not_confirmed, show_server_down, signed_in_owner

# The two sections where the papers say to get help carry a label in words, not just a color.
SECTION_CHIPS = {
    "call_911": ("Call 911", "CALL_911"),
    "call_care_team": ("Care team", "CALL_CARE_TEAM"),
}


def _medicine_card(index: int, medicine: SummaryMedicine) -> None:
    """One medicine in its own card: how to take it, and that the patient confirmed it."""
    with (
        ui.column()
        .classes("ac-card fade-up gap-2")
        .style(f"animation-delay:{min(index, 6) * 60}ms")
    ):
        with ui.row().classes("w-full items-start justify-between no-wrap gap-3"):
            with ui.column().classes("gap-0"):
                ui.label(medicine.name).classes("ac-h2")
                if medicine.other_names:
                    ui.label(f"Also called {', '.join(medicine.other_names)}").classes("ac-small")
            words = medicine_card_chip(medicine.status, medicine.as_needed)
            if words:
                chip(*words)
        inactive = medicine.status in ("STOPPED", "PAUSED")  # nothing to take, so no how-to
        if not inactive:
            if medicine.dose:
                ui.label(f"Strength listed: {medicine.dose}").classes("ac-lead")
            if medicine.instruction_quote:
                ui.label("Your papers' full medicine entry:").classes("ac-small")
                ui.label(medicine.instruction_quote).classes("whitespace-pre-wrap")
            else:
                ui.label(
                    "The full original instructions could not be verified here. "
                    "Please check your papers or ask your pharmacist."
                ).classes("ac-small")
            if medicine.course == "ended":
                alert(ended_note(medicine.end_date) or FINISHED_NOTE)
            elif medicine.end_date:
                ui.label(f"Last day: {medicine.end_date}").classes("ac-small")
            if medicine.course == "needs_last_day":
                alert(NEEDS_LAST_DAY_NOTE)
        if medicine.note:
            ui.label(medicine.note)
        with ui.row().classes("w-full items-center gap-2"):
            chip("You confirmed this", "NEUTRAL", icon="check_circle")
            if medicine.source_page:
                ui.label(f"From your papers, page {medicine.source_page}").classes("ac-small")
        if not inactive:
            button(
                "Ask what it's for",
                kind="soft",
                arrow=False,
                href=f"/ask?about={index}",
            )


@ui.page("/summary")
async def summary_page(request: Request) -> None:
    found = await signed_in_owner(request)
    if found is None:
        return
    me, patient = found
    try:
        summary = await backend.get_summary(session_token(request), patient.id)
    except NotSignedIn:
        ui.navigate.to("/")
        return
    except BackendUnavailable:
        show_server_down()
        return
    if summary is None:
        show_not_confirmed(me, patient, "/summary")
        return

    with app_shell(me, active="/summary"):
        with ui.column().classes("gap-2 fade-up"):
            ui.label("Your summary").classes("ac-title")
            ui.label(summary.intro).classes("ac-lead")

        # What changed comes first: testers could not find it further down the page.
        if summary.medicines:
            changes = what_changed(summary.medicines)
            with ui.column().classes("ac-card gap-3").props("id=what-changed"):
                ui.label(WHAT_CHANGED_TITLE).classes("ac-h2")
                if not changes:
                    ui.label(WHAT_CHANGED_NONE).classes("ac-soft")
                with ui.element("div").classes("ac-list-rows w-full"):
                    for name, status, note in changes:
                        with ui.element("div").classes("ac-list-row"):
                            with ui.column().classes("gap-0").style("min-width:0"):
                                ui.label(name).classes("font-semibold")
                                if note:
                                    ui.label(note).classes("ac-small")
                            chip(STATUS_WORDS[status], status)
                if any(section.key == "document_changes" for section in summary.sections):
                    ui.link(
                        "You edited some details. Review them below.", "#document-changes"
                    ).classes("ac-rail-link")
                elif any(section.key == "your_changes" for section in summary.sections):
                    ui.link("See the details you changed.", "#your-changes").classes("ac-rail-link")

        if summary.abbreviation_notes:
            with ui.expansion("Words in your papers", icon="menu_book").classes("ac-card w-full"):
                for note in summary.abbreviation_notes:
                    ui.label(f"{note.term}: {note.meaning}").classes("font-bold")
                    ui.link(note.source, note.url, new_tab=True).classes("ac-small")
                    ui.label(f"Your papers use {note.term} on page {note.page}.").classes(
                        "ac-small"
                    )
                ui.label("These are reference definitions, not a diagnosis or a new instruction.")

        if summary.medicine_purposes:
            with ui.column().classes("ac-card fade-up gap-3"):
                ui.label("What are my medicines for?").classes("ac-h2")
                ui.label(
                    "These are the reasons written in your uploaded medicine instructions. "
                    "A medicine's name alone does not tell us why it was prescribed for you."
                )
                for purpose in summary.medicine_purposes:
                    with ui.column().classes("gap-1 w-full"):
                        ui.label(purpose.name).classes("font-bold")
                        if purpose.quote:
                            ui.label("Your medicine instructions say:").classes("ac-small")
                            ui.label(purpose.quote).classes("whitespace-pre-wrap")
                            ui.label(f"From your papers, page {purpose.page}").classes("ac-small")
                        else:
                            ui.label(
                                "I could not verify a purpose in these medicine instructions. "
                                "Please ask your care team or pharmacist."
                            ).classes("ac-small")
                ui.label(
                    "This repeats your papers; it is not a new instruction to take a medicine."
                ).classes("ac-small")

        elif summary.medicines:
            with ui.column().classes("ac-card fade-up gap-2"):
                ui.label("What are my medicines for?").classes("ac-h2")
                ui.label(
                    "I could not verify medicine purposes in this document format. "
                    "Please check your papers or ask your care team or pharmacist."
                )

        if summary.medicines:
            with ui.column().classes("gap-1 fade-up"):
                ui.label("Your medicines").classes("ac-h2")
                ui.label(confirmed_note(summary.confirmed_at)).classes("ac-small")
            for index, medicine in enumerate(summary.medicines):
                _medicine_card(index, medicine)

        if summary.possible_missed_lines:
            with ui.column().classes("ac-card fade-up"):
                ui.label(MISSED_SUMMARY_TITLE).classes("ac-h2")
                ui.label(MISSED_SUMMARY_INTRO)
                for line in summary.possible_missed_lines:
                    ui.label(missed_line_label(line.page, line.excerpt)).classes("ac-small")

        for index, section in enumerate(summary.sections):
            if section.key == "medicines" and summary.medicines:
                continue  # shown above, one card for each
            if section.key == "diet":
                continue  # on the Recommendations page; a link follows below
            card = ui.column().classes("ac-card fade-up")
            if section.key == "document_changes":
                card.props("id=document-changes")
            if section.key == "your_changes":
                card.props("id=your-changes")
            with card:
                with ui.row().classes("w-full items-center justify-between no-wrap gap-3"):
                    ui.label(section.title).classes("ac-h2")
                    label = SECTION_CHIPS.get(section.key)
                    if label:
                        chip(*label)
                if section.key == "your_changes":
                    ui.label(YOUR_CHANGES_LEAD).classes("ac-soft")
                    for line in section.lines:
                        ui.label(line.text)
                    continue
                if section.key == "document_changes":
                    ui.label(
                        "Edited details need review. Open an item to compare the original "
                        "extraction, your edit and the relevant words in the paper."
                    )
                    for index, line in enumerate(section.lines, 1):
                        with ui.expansion(
                            f"Review changed item {index}", icon="fact_check"
                        ).classes("ac-fix w-full"):
                            ui.label(line.text).classes("whitespace-pre-wrap")
                    continue
                for line in section.lines:
                    with ui.column().classes("gap-0"):
                        ui.label(line.text)
                        if line.source_page:
                            ui.label(f"From your papers, page {line.source_page}").classes(
                                "ac-small"
                            )

        if any(section.key == "diet" for section in summary.sections):
            with ui.column().classes("ac-card fade-up"):
                ui.label(SUMMARY_FOOD_LINK)
                button("Open Recommendations", kind="soft", href="/recommendations")
        button("See your schedule", href="/schedule")
        button("Home", kind="ghost", href="/")
