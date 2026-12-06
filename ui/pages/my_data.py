"""My data: where the patient manages the information AfterCare holds about them (ADR-0062).

Owner only. It links to the places that change the details, and holds the delete control, kept
apart from the one-step-at-a-time Review flow where a destructive button does not belong.
"""

from fastapi import Request
from nicegui import ui

from ui.backend import session_token
from ui.components.basics import button
from ui.components.my_data import my_data_card
from ui.components.shell import app_shell
from ui.content import CHECK_DETAILS_BUTTON, MY_DATA_INTRO, MY_DATA_TITLE, UPLOAD_NEW_BUTTON
from ui.layout import signed_in_owner


@ui.page("/my-data")
async def my_data_page(request: Request) -> None:
    found = await signed_in_owner(request)  # an aide is refused here, like on every owner page
    if found is None:
        return
    me, patient = found
    with app_shell(me, active="/my-data"):
        with ui.column().classes("gap-2 fade-up"):
            ui.label(MY_DATA_TITLE).classes("ac-title")
            ui.label(MY_DATA_INTRO).classes("ac-lead")
        with ui.column().classes("ac-card fade-up w-full gap-2"):
            button(CHECK_DETAILS_BUTTON, kind="soft", href="/confirm")
            button(UPLOAD_NEW_BUTTON, kind="soft", href="/upload")
        my_data_card(patient.id, session_token(request))
        button("Home", kind="ghost", href="/")
