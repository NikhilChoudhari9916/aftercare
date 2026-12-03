"""The "My data" card and its delete dialog (ADR-0062). Owner only."""

from collections.abc import Callable

from nicegui import ui

from ui.api_client import BackendUnavailable, NotSignedIn, Rejected
from ui.backend import backend
from ui.components.basics import alert, button, tip
from ui.content import (
    DELETE_CANCEL_BUTTON,
    DELETE_CARD_TITLE,
    DELETE_DIALOG_TITLE,
    DELETE_DONE_BUTTON,
    DELETE_DONE_TITLE,
    DELETE_FINAL_BUTTON,
    DELETE_TYPE_LABEL,
    DELETE_WORKING,
    MY_DATA_BUTTON,
    MY_DATA_CANNOT_UNDO,
    MY_DATA_LEAD,
    MY_DATA_SIGN_IN_STAYS,
    MY_DATA_WILL_DELETE,
    SERVER_DOWN,
    delete_word_matches,
    deleted_message,
)


def _what_happens() -> None:
    """The same plain words on the card and in the dialog, so nothing is a surprise."""
    ui.label("This deletes:").classes("font-bold")
    with ui.element("ul").classes("m-0 pl-5 list-disc"):
        for line in MY_DATA_WILL_DELETE:
            with ui.element("li"):
                ui.label(line)
    ui.label(MY_DATA_CANNOT_UNDO).classes("font-bold")
    ui.label(MY_DATA_SIGN_IN_STAYS)


def my_data_card(patient_id: str, token: str | None) -> None:
    with ui.column().classes("ac-card fade-up w-full gap-2"):
        open_dialog = _build_dialog(patient_id, token)
        ui.label(DELETE_CARD_TITLE).classes("ac-h2")
        ui.label(MY_DATA_LEAD)
        _what_happens()
        button(
            MY_DATA_BUTTON,
            kind="ghost",
            arrow=False,
            on_click=open_dialog,
        )


def _build_dialog(patient_id: str, token: str | None) -> Callable[[], None]:
    """Build the dialog once, and return the function that opens it empty."""
    with ui.dialog() as dialog, ui.card().classes("ac-card"):
        with ui.column().classes("gap-2 w-full") as ask:
            ui.label(DELETE_DIALOG_TITLE).classes("ac-h2")
            _what_happens()
            typed = ui.input(DELETE_TYPE_LABEL).props("outlined autocomplete=off").classes("w-full")
            problem = alert("")
            problem.set_visibility(False)
            with ui.row().classes("gap-2"):
                # Cancel is the default focus, so a stray Enter keeps the data.
                cancel = button(
                    DELETE_CANCEL_BUTTON, kind="soft", arrow=False, on_click=dialog.close
                )
                cancel.props("autofocus")
                final = button(DELETE_FINAL_BUTTON, kind="ghost", arrow=False)
                final.set_enabled(False)

        with ui.column().classes("gap-2 w-full") as done:
            ui.label(DELETE_DONE_TITLE).classes("ac-h2")
            result_note = tip("")
            result_note.props('role="status"')
            button(DELETE_DONE_BUTTON, arrow=False, on_click=lambda: ui.navigate.to("/"))
        done.set_visibility(False)

        typed.on_value_change(lambda e: final.set_enabled(delete_word_matches(e.value)))

        async def delete_now() -> None:
            # The button is disabled until the word matches, but check again here: the handler
            # is the thing that deletes.
            if not delete_word_matches(typed.value):
                return
            problem.set_visibility(False)
            final.set_enabled(False)
            final.set_text(DELETE_WORKING)
            try:
                outcome = await backend.delete_my_data(token, patient_id)
            except Rejected as error:
                problem.set_text(str(error))
            except NotSignedIn:
                ui.navigate.to("/")
                return
            except BackendUnavailable:
                problem.set_text(SERVER_DOWN)
            else:
                result_note.set_text(deleted_message(outcome.files_removed))
                ask.set_visibility(False)
                done.set_visibility(True)
                dialog.props("persistent")  # the page behind it is stale; only "Go to home" leaves
                return
            problem.set_visibility(True)
            final.set_text(DELETE_FINAL_BUTTON)
            final.set_enabled(delete_word_matches(typed.value))

        final.on_click(delete_now)

    def open_empty() -> None:
        typed.set_value("")
        problem.set_visibility(False)
        dialog.open()

    return open_empty
