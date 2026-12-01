"""People who can help: invite an aide, choose their alerts, remove them (ADR-0060).

The patient's page. An aide sees the schedule and, if the patient chooses, gets emergency emails.
The page only collects choices: the backend decides what is allowed and answers in plain words.
"""

from fastapi import Request
from nicegui import ui

from ui.api_client import (
    AccessList,
    Aide,
    AlertChoice,
    BackendUnavailable,
    NotSignedIn,
    OpenInvite,
    Rejected,
)
from ui.backend import backend, session_token
from ui.components.basics import alert, button, tip
from ui.components.shell import app_shell
from ui.content import (
    ACCESS_LEAD,
    ACCESS_SAME_LOGIN,
    ACCESS_TITLE,
    ALERT_CARE_TEAM_LABEL,
    ALERT_EMERGENCY_LABEL,
    ALERTS_EXPLAINER,
    CANCEL_INVITE,
    INVITE_BUTTON,
    INVITE_HOW,
    INVITE_LABEL,
    INVITE_SENT,
    NO_AIDES,
    REMOVE_AIDE,
    TEST_BUTTON,
    TEST_FAILED,
    TEST_SENT,
    alerts_summary,
    expires_note,
)
from ui.layout import show_server_down, signed_in_owner

SERVER_DOWN = "AfterCare can't reach its server right now. Please try again."


@ui.page("/access")
async def access_page(request: Request) -> None:
    found = await signed_in_owner(request)
    if found is None:
        return
    me, patient = found
    token = session_token(request)
    try:
        access = await backend.get_access(token, patient.id)
    except NotSignedIn:
        ui.navigate.to("/")
        return
    except (BackendUnavailable, Rejected):
        show_server_down()
        return

    with app_shell(me, active="/access"):
        with ui.column().classes("gap-2 fade-up"):
            ui.label(ACCESS_TITLE).classes("ac-title")
            ui.label(ACCESS_LEAD).classes("ac-lead")
        tip(ACCESS_SAME_LOGIN)
        _invite_card(patient.id, token)
        if access.aides:
            for aide in access.aides:
                _aide_card(aide, patient.id, token)
        else:
            with ui.column().classes("ac-card"):
                ui.label(NO_AIDES)
        if access.invites:
            _open_invites(access, patient.id, token)
        button("Home", kind="ghost", href="/")


async def _run(action, note: ui.label, *, reload: bool = False) -> bool:
    """Run one backend call. Shows the backend's own sentence if it refuses. True if it worked."""
    note.set_visibility(False)
    try:
        await action()
    except Rejected as error:
        note.set_text(str(error))
        note.set_visibility(True)
        return False
    except NotSignedIn:
        ui.navigate.to("/")
        return False
    except BackendUnavailable:
        note.set_text(SERVER_DOWN)
        note.set_visibility(True)
        return False
    if reload:
        ui.navigate.reload()
    return True


def _invite_card(patient_id: str, token: str | None) -> None:
    with ui.column().classes("ac-card fade-up w-full gap-2"):
        ui.label("Invite an aide").classes("ac-h2")
        ui.label(INVITE_HOW).classes("ac-small")
        email = ui.input(INVITE_LABEL).props("outlined type=email").classes("w-full")
        problem = alert("")
        problem.set_visibility(False)
        done = ui.label("").classes("ac-tip").props('role="status"')
        done.set_visibility(False)

        async def send() -> None:
            done.set_visibility(False)
            address = (email.value or "").strip()
            if await _run(lambda: backend.invite_aide(token, patient_id, address), problem):
                done.set_text(INVITE_SENT)
                done.set_visibility(True)
                ui.timer(1.2, ui.navigate.reload, once=True)

        email.on("keydown.enter", send)
        button(INVITE_BUTTON, on_click=send, arrow=False)


def _aide_card(aide: Aide, patient_id: str, token: str | None) -> None:
    with ui.column().classes("ac-card fade-up w-full gap-2"):
        ui.label(aide.display_name).classes("ac-h2")
        ui.label(aide.email).classes("ac-small")
        ui.label(alerts_summary(aide.alerts.tier1, aide.alerts.tier2)).classes("ac-small")
        ui.label(ALERTS_EXPLAINER).classes("ac-small")
        problem = alert("")
        problem.set_visibility(False)
        done = ui.label("").classes("ac-tip").props('role="status"')
        done.set_visibility(False)

        emergency = ui.switch(ALERT_EMERGENCY_LABEL, value=aide.alerts.tier1)
        care_team = ui.switch(ALERT_CARE_TEAM_LABEL, value=aide.alerts.tier2)
        care_team.set_enabled(aide.alerts.tier1)  # care team alerts are an addition to emergencies

        async def save() -> None:
            done.set_visibility(False)
            choice = AlertChoice(tier1=bool(emergency.value), tier2=bool(care_team.value))
            if await _run(
                lambda: backend.set_alerts(token, patient_id, aide.user_id, choice), problem
            ):
                done.set_text("Saved.")
                done.set_visibility(True)

        async def emergency_changed() -> None:
            if not emergency.value:
                care_team.set_value(False)
            care_team.set_enabled(bool(emergency.value))
            await save()

        emergency.on_value_change(emergency_changed)
        care_team.on_value_change(save)

        async def test() -> None:
            done.set_visibility(False)
            sent = {"ok": False}

            async def go() -> None:
                sent["ok"] = await backend.test_alert(token, patient_id, aide.user_id)

            if await _run(go, problem):
                if sent["ok"]:
                    done.set_text(TEST_SENT)
                    done.set_visibility(True)
                else:
                    problem.set_text(TEST_FAILED)
                    problem.set_visibility(True)

        with ui.row().classes("w-full gap-2"):
            button(TEST_BUTTON, kind="soft", arrow=False, on_click=test)
            button(
                REMOVE_AIDE,
                kind="ghost",
                arrow=False,
                on_click=lambda: _confirm_remove(aide, patient_id, token, problem),
            )


def _confirm_remove(aide: Aide, patient_id: str, token: str | None, problem: ui.label) -> None:
    with ui.dialog() as dialog, ui.card():
        ui.label(f"Remove {aide.display_name}?").classes("ac-h2")
        ui.label("They will no longer see your schedule or get alerts. You can invite them again.")

        async def remove() -> None:
            dialog.close()
            await _run(
                lambda: backend.revoke_aide(token, patient_id, aide.user_id), problem, reload=True
            )

        with ui.row().classes("gap-2"):
            button("Keep access", kind="ghost", arrow=False, on_click=dialog.close)
            button(REMOVE_AIDE, arrow=False, on_click=remove)
    dialog.open()


def _open_invites(access: AccessList, patient_id: str, token: str | None) -> None:
    with ui.column().classes("ac-card fade-up w-full gap-2"):
        ui.label("Waiting to accept").classes("ac-h2")
        problem = alert("")
        problem.set_visibility(False)
        for invite in access.invites:
            _invite_row(invite, patient_id, token, problem)


def _invite_row(invite: OpenInvite, patient_id: str, token: str | None, problem: ui.label) -> None:
    with ui.row().classes("w-full items-center justify-between gap-2"):
        with ui.column().classes("gap-0"):
            ui.label(invite.email)
            ui.label(expires_note(invite.expires_at)).classes("ac-small")
        button(
            CANCEL_INVITE,
            kind="ghost",
            arrow=False,
            on_click=lambda: _run(
                lambda: backend.cancel_invite(token, patient_id, invite.id), problem, reload=True
            ),
        )
