"""Recommendations: the food and drink limits from the patient's papers, to come back to.

The papers' limits come first, in their own words. With the diet agent switched on (ADR-0073),
a button below them asks it in Ask, where its answer shows each source.
"""

from fastapi import Request
from nicegui import ui

from ui.api_client import BackendUnavailable, NotSignedIn
from ui.backend import backend, session_token
from ui.components.basics import button
from ui.components.shell import app_shell
from ui.content import (
    DIET_ASK_BUTTON,
    DIET_GUIDANCE_LEAD,
    DIET_GUIDANCE_TITLE,
    FOOD_AND_DRINK_TITLE,
    RECOMMENDATIONS_EMPTY,
    RECOMMENDATIONS_LEAD,
    RECOMMENDATIONS_TITLE,
    recommendation_text,
)
from ui.layout import show_not_confirmed, show_server_down, signed_in_owner


@ui.page("/recommendations")
async def recommendations_page(request: Request) -> None:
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
        show_not_confirmed(me, patient, "/recommendations")
        return

    limits = next((s.lines for s in summary.sections if s.key == "diet"), [])
    with app_shell(me, active="/recommendations"):
        with ui.column().classes("gap-2 fade-up"):
            ui.label(RECOMMENDATIONS_TITLE).classes("ac-title")
            ui.label(RECOMMENDATIONS_LEAD).classes("ac-lead")
        with ui.column().classes("ac-card fade-up"):
            ui.label(FOOD_AND_DRINK_TITLE).classes("ac-h2")
            if not limits:
                ui.label(RECOMMENDATIONS_EMPTY)
            for line in limits:
                with ui.column().classes("gap-0"):
                    original = recommendation_text(line.text)
                    expanded = original.replace(" Na ", " sodium (Na) ")
                    ui.label(expanded).classes("font-bold text-lg")
                    if expanded != original:
                        ui.label(f"Original wording: {original}").classes("ac-small")
                        ui.link(
                            "Na means sodium — UCSF abbreviation key",
                            "https://hospitalhandbook.ucsf.edu/appendix-b-abbreviations/appendix-b-abbreviations-0",
                            new_tab=True,
                        ).classes("ac-small")
                    if line.source_page:
                        ui.label(f"From your papers, page {line.source_page}").classes("ac-small")
        if me.diet_agent:
            with ui.column().classes("ac-card fade-up gap-3"):
                ui.label(DIET_GUIDANCE_TITLE).classes("ac-h2")
                ui.label(DIET_GUIDANCE_LEAD)
                button(DIET_ASK_BUTTON, href="/ask?topic=diet", fit=True)
        button("Home", kind="ghost", href="/")
