import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from nicegui import app, ui

from ui.api_client import BackendUnavailable, Me, NotSignedIn, Rejected
from ui.backend import BACKEND_URL, backend, session_token
from ui.components.art import preview_card
from ui.components.basics import alert, button, chip, icon_bubble
from ui.components.shell import app_shell
from ui.content import (
    ACCEPT_BUTTON,
    HELPING_NOTE,
    HELPING_TITLE,
    HOW_IT_WORKS,
    PENDING_TITLE,
    describe_role,
    dev_sign_in_form,
    error_message,
    helps_with,
    pending_invite_text,
    sign_in_url,
)
from ui.layout import show_server_down
from ui.pages import (  # noqa: F401  (importing registers the pages)
    access,
    ask,
    confirm,
    recommendations,
    schedule,
    summary,
    upload,
    visit_prep,
)
from ui.security import SecurityHeadersMiddleware
from ui.theme import apply_theme

# ui/ never imports from app/, so it reads the few settings it needs itself.
UI_URL = os.environ.get("UI_URL", "http://localhost:8080")
UI_HOST = os.environ.get("UI_HOST", "127.0.0.1")
UI_PORT = urlsplit(UI_URL).port or 8080
DEV_LOGIN = os.environ.get("DEV_LOGIN", "").lower() in {"1", "true", "yes"}

app.add_middleware(SecurityHeadersMiddleware)
app.add_static_files("/static", Path(__file__).parent / "static")  # our own font, nothing external

# Open to the patient and to an aide (an aide may read, ADR-0032).
READ_ACTIONS = (
    ("article", "Your summary", "Your papers in plain words", "/summary", False),
    (
        "event_available",
        "Your schedule",
        "Medicines by time, and a calendar file",
        "/schedule",
        True,
    ),
    (
        "restaurant",
        "Recommendations",
        "Food and drink limits from your papers",
        "/recommendations",
        False,
    ),
    ("forum", "Ask a question", "Short answers from your papers", "/ask", False),
)

# Little round icons on the badge, like the row of faces in the reference design.
BADGE_ICONS = (("favorite", "#FFB3A3"), ("medication", "#9FE7CF"), ("event", "#FFD98A"))


@ui.page("/")
async def home(request: Request, error: str | None = None) -> None:
    apply_theme()
    try:
        me = await backend.me(session_token(request))
    except BackendUnavailable:
        show_server_down()
        return

    with app_shell(me, wide=me is None, active="/"):
        if me is None:
            try:
                google_available = await backend.google_available()
            except BackendUnavailable:
                google_available = None
            signed_out(error, google_available=google_available)
        else:
            await signed_in(me, session_token(request))


def signed_out(error: str | None, *, google_available: bool | None = None) -> None:
    with ui.element("section").classes("ac-panel fade-up"):
        with ui.element("div").classes("ac-panel-copy"):
            with ui.element("div").classes("ac-badge"):
                with ui.element("div").classes("ac-avatars"):
                    for icon, color in BADGE_ICONS:
                        with ui.element("span").style(f"background:{color}"):
                            ui.icon(icon).classes("text-base")
                ui.label("Plain-language help for your first 30 days home")
            ui.label("Understand your hospital papers, in plain words").classes("ac-title")
            ui.label(
                "Upload your discharge papers and check each medicine and detail "
                "against your own words, step by step."
            ).classes("ac-lead").style("max-width:32rem")
            message = error_message(error)
            if message:
                alert(message)
            with ui.column().classes("gap-2 w-full").props("id=sign-in"):
                if google_available is False:
                    ui.label("Google sign-in is not available on this copy of AfterCare.").classes(
                        "ac-small"
                    )
                    if DEV_LOGIN:
                        ui.label("For this test, choose Test patient Alex or Sam below.").classes(
                            "ac-small"
                        )
                    else:
                        ui.label("Please ask the project team to set up sign-in.").classes(
                            "ac-small"
                        )
                else:
                    button("Sign in with Google", href=sign_in_url(BACKEND_URL), fit=True)
            if DEV_LOGIN:
                ui.label("Test sign-in (development only, synthetic people)").classes("ac-small")
                with ui.row().classes("w-full gap-3 no-wrap").style("max-width:30rem"):
                    for persona, label in (
                        ("alex", "Test patient Alex"),
                        ("sam", "Test patient Sam"),
                    ):
                        ui.html(
                            dev_sign_in_form(BACKEND_URL, persona, label), sanitize=False
                        ).classes("w-full")
        preview_card()

    with ui.element("section").classes("w-full gap-4 mt-6").props("id=how"):
        ui.label("How it works").classes("ac-eyebrow")
        ui.label("Three calm steps").classes("ac-title").style("font-size:clamp(1.8rem,5vw,2.6rem)")
        with ui.element("div").classes("grid gap-4 w-full sm:grid-cols-3 mt-2"):
            for index, (icon, title, text, soon) in enumerate(HOW_IT_WORKS):
                with (
                    ui.column()
                    .classes("ac-glass-card fade-up")
                    .style(f"animation-delay:{index * 90}ms")
                ):
                    with ui.row().classes("w-full items-center justify-between"):
                        icon_bubble(icon, warm=index == 1)
                        ui.label(f"0{index + 1}").classes("ac-step-number")
                    ui.label(title).classes("font-bold text-lg")
                    ui.label(text).classes("ac-small")
                    if soon:
                        chip("Coming soon", "NEUTRAL")


async def signed_in(me: Me, token: str | None) -> None:
    first_name = me.user.display_name.split(" ")[0]
    with ui.column().classes("gap-2 fade-up"):
        ui.label(f"Hello, {first_name}").classes("ac-title")
        ui.label(describe_role(me)).classes("ac-lead")
    await invitations(token)
    helping(me)
    is_owner = any(patient.role == "OWNER" for patient in me.patients)
    owner_actions = (
        ("upload_file", "Upload your papers", "Start with your discharge PDF", "/upload", False),
        (
            "fact_check",
            "Check what we found",
            "Review each item next to your papers",
            "/confirm",
            True,
        ),
    )
    visit_actions = (
        (
            "assignment",
            "Prepare for your visit",
            "Your reports and questions for your care team",
            "/visit-prep",
            False,
        ),
    )
    actions = (
        *(owner_actions if is_owner else ()),
        *READ_ACTIONS,
        *(visit_actions if is_owner else ()),
    )
    for index, (icon, title, text, target, warm) in enumerate(actions):
        with (
            ui.link(target=target)
            .classes("ac-action fade-up")
            .style(f"animation-delay:{index * 90}ms")
        ):
            with ui.row().classes("ac-glass-card no-wrap"):
                icon_bubble(icon, warm=warm)
                with ui.column().classes("gap-0 grow"):
                    ui.label(title).classes("font-bold text-lg")
                    ui.label(text).classes("ac-small")
                with ui.element("span").classes("ac-arrow"):
                    ui.icon("arrow_forward").classes("text-lg")


async def invitations(token: str | None) -> None:
    """Invitations to help someone as an aide, each with an Accept button (ADR-0060)."""
    try:
        pending = await backend.pending_invites(token)
    except (NotSignedIn, BackendUnavailable):
        return  # the home page still works without them
    for invite in pending:
        with ui.column().classes("ac-card fade-up w-full gap-2"):
            ui.label(PENDING_TITLE).classes("ac-h2")
            ui.label(pending_invite_text(invite.invited_by))
            problem = alert("")
            problem.set_visibility(False)

            async def accept(invite_id: str = invite.id, problem: ui.label = problem) -> None:
                try:
                    patient_id = await backend.accept_invite(token, invite_id)
                except Rejected as error:
                    problem.set_text(str(error))
                    problem.set_visibility(True)
                except (NotSignedIn, BackendUnavailable):
                    problem.set_text(
                        "AfterCare can't reach its server right now. Please try again."
                    )
                    problem.set_visibility(True)
                else:
                    ui.navigate.to(f"/schedule?patient={patient_id}")

            button(ACCEPT_BUTTON, on_click=accept, arrow=False)


def helping(me: Me) -> None:
    """The people this person helps as an aide, each linking to that person's schedule."""
    helped = helps_with(me.patients)
    if not helped:
        return
    with ui.column().classes("ac-card fade-up w-full gap-2"):
        ui.label(HELPING_TITLE).classes("ac-h2")
        ui.label(HELPING_NOTE).classes("ac-small")
        for patient in helped:
            name = patient.owner_name or "Someone"
            button(
                f"{name}'s schedule",
                kind="soft",
                arrow=False,
                href=f"/schedule?patient={patient.id}",
            )


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(
        host=UI_HOST,
        port=UI_PORT,
        title="AfterCare",
        reload=False,
        show=False,
        show_welcome_message=False,
    )
