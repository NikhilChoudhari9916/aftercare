import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from nicegui import app, ui

from ui.api_client import BackendUnavailable, Draft, Me, NotSignedIn, Rejected
from ui.backend import BACKEND_URL, backend, session_token
from ui.components.basics import alert, button
from ui.components.shell import app_shell
from ui.content import (
    ACCEPT_BUTTON,
    HELPING_NOTE,
    HELPING_TITLE,
    PENDING_TITLE,
    SETUP_CHECK_TEXT,
    SETUP_LEAD,
    SETUP_STEPS,
    SETUP_UPLOAD_TEXT,
    dev_sign_in_form,
    error_message,
    found_sentence,
    helps_with,
    pending_invite_text,
    setup_stage,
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
from ui.pages.ask import ask_workspace
from ui.security import SecurityHeadersMiddleware
from ui.theme import apply_theme

# ui/ never imports from app/, so it reads the few settings it needs itself.
UI_URL = os.environ.get("UI_URL", "http://localhost:8080")
UI_HOST = os.environ.get("UI_HOST", "127.0.0.1")
UI_PORT = urlsplit(UI_URL).port or 8080
DEV_LOGIN = os.environ.get("DEV_LOGIN", "").lower() in {"1", "true", "yes"}

app.add_middleware(SecurityHeadersMiddleware)
app.add_static_files("/static", Path(__file__).parent / "static")  # our own font, nothing external

HOW_STEPS = (
    ("Upload your papers", "Add the PDF from the hospital. AfterCare reads every page."),
    (
        "Check what we found",
        "Look at each medicine and detail, one at a time. Nothing is used until you confirm it.",
    ),
    (
        "Ask anything",
        "Every answer shows its page. If your papers don't say, AfterCare tells you so.",
    ),
)


@ui.page("/")
async def home(request: Request, error: str | None = None) -> None:
    apply_theme()
    token = session_token(request)
    try:
        me = await backend.me(token)
    except BackendUnavailable:
        show_server_down()
        return
    if me is None:
        try:
            google_available = await backend.google_available()
        except BackendUnavailable:
            google_available = None
        with app_shell(None, wide=True, active="/"):
            signed_out(error, google_available=google_available)
        return

    owner = next((p for p in me.patients if p.role == "OWNER"), None)
    if owner is None:
        with app_shell(me, active="/"):
            await aide_home(me, token)
        return

    # A patient's home is Ask once the papers are confirmed, else the setup steps (ADR-0068).
    try:
        summary = await backend.get_summary(token, owner.id)
    except NotSignedIn:
        ui.navigate.to("/")
        return
    except BackendUnavailable:
        show_server_down()
        return
    if summary is not None:

        async def extras() -> None:
            await invitations(token)
            helping(me)

        await ask_workspace(request, me, owner, summary, extras=extras)
        return
    try:
        draft = await backend.get_draft(token, owner.id)
    except (NotSignedIn, BackendUnavailable):
        draft = None
    with app_shell(me, active="/"):
        await setup_home(me, token, draft)


def signed_out(error: str | None, *, google_available: bool | None = None) -> None:
    with ui.element("div").classes("ac-landing"):
        with ui.element("section").classes("ac-landing-hero"):
            with ui.element("div").classes("ac-landing-copy"):
                ui.label("For your first 30 days home").classes("ac-eyebrow")
                ui.label("Your hospital papers, answered.").classes("ac-landing-title")
                ui.label(
                    "Ask in your own words. AfterCare answers only from the papers you confirmed, "
                    "and puts the page right beside the answer, so you can see exactly where it "
                    "came from."
                ).classes("ac-lead").style("font-size:1.15rem;max-width:520px")
                message = error_message(error)
                if message:
                    alert(message)
                with ui.element("div").classes("flex flex-wrap gap-3").props("id=sign-in"):
                    if google_available is False:
                        ui.label("Google sign-in is not available on this copy of AfterCare.")
                    else:
                        button("Sign in with Google", href=sign_in_url(BACKEND_URL), fit=True)
                    button("How it works", kind="soft", href="#how", fit=True)
                if google_available is False and not DEV_LOGIN:
                    ui.label("Please ask the project team to set up sign-in.").classes("ac-small")
                if DEV_LOGIN:
                    # A grid of equal buttons: two sit side by side, and more test people
                    # wrap into tidy rows instead of a ragged line.
                    with ui.element("div").classes("flex flex-col gap-2 w-full"):
                        ui.label("Development only, synthetic people").classes("ac-small")
                        with ui.element("div").classes("ac-test-people"):
                            for persona, label in (
                                ("alex", "Test patient Alex"),
                                ("sam", "Test patient Sam"),
                            ):
                                ui.html(
                                    dev_sign_in_form(BACKEND_URL, persona, label), sanitize=False
                                )
            _example_art()

        with ui.element("section").classes("flex flex-col gap-8").props("id=how"):
            ui.label("How it works").classes("ac-eyebrow")
            with ui.element("ol").classes("ac-how"):
                for number, (title, text) in enumerate(HOW_STEPS, start=1):
                    with ui.element("li"):
                        ui.label(f"0{number}").classes("ac-step-number")
                        ui.html(f"<h2>{title}</h2>", sanitize=False)  # our own fixed words
                        ui.label(text).classes("ac-soft")

        with ui.element("section").classes("ac-landing-foot"):
            ui.label(
                "AfterCare explains your papers. It is not medical advice and cannot diagnose. "
                "It never tells you to start, stop, skip or change a medicine."
            ).classes("ac-soft").style("max-width:720px")
            with ui.element("span").classes("ac-emergency-text").style("color:var(--danger-dark)"):
                ui.element("span").classes("ac-dot").style(
                    "width:8px;height:8px;border-radius:50%;background:var(--danger)"
                )
                ui.label("If this might be an emergency, call 911 now.")


def _example_art() -> None:
    """An answer beside its page. Made-up example words, labelled as such."""
    with (
        ui.element("div")
        .classes("ac-landing-art")
        .props('role="img" aria-label="Example: an answer shown beside the page it came from"')
    ):
        with ui.element("div").classes("ac-art-page"):
            ui.label("DISCHARGE SUMMARY · PAGE 2").classes("ac-page-caption")
            ui.element("span").classes("ac-art-bar").style(
                "width:52%;height:10px;background:#191C1B"
            )
            for width in (92, 84, 88):
                ui.element("span").classes("ac-art-bar").style(f"width:{width}%")
            ui.label("Metoprolol 25 mg by mouth, once daily in the evening. NEW.").classes(
                "ac-page-line is-selected"
            ).style("margin-top:8px;font-size:0.85rem")
            for width in (90, 76, 86, 60, 82):
                ui.element("span").classes("ac-art-bar").style(f"width:{width}%")
        with ui.element("div").classes("ac-art-answer"):
            ui.label("Which medicine is new?").classes("ac-art-q")
            ui.html(
                "<p style='margin:0;font-size:0.95rem'><b>Metoprolol 25 mg</b> is new. Your papers "
                "say to take it once a day in the evening.<span class='ac-cite'>Page 2</span></p>",
                sanitize=False,
            )
        ui.label("Example, made-up data").classes("ac-small").style(
            "position:absolute;left:0;bottom:0"
        )


async def setup_home(me: Me, token: str | None, draft: Draft | None) -> None:
    """Before the papers are confirmed: where the patient is, and the one next step."""
    stage = setup_stage(False, draft.status if draft else None)
    first_name = me.user.display_name.split(" ")[0]
    with ui.column().classes("gap-2"):
        ui.label(f"Hi {first_name}").classes("ac-title")  # plain text: escaped
        ui.label(SETUP_LEAD).classes("ac-lead").style("font-size:1.15rem")
    with (
        ui.element("div")
        .classes("ac-setup-bar")
        .props(
            f'role="progressbar" aria-label="Setup" aria-valuemin="1" aria-valuemax="3" '
            f'aria-valuenow="{stage + 1}" aria-valuetext="Step {stage + 1} of 3"'
        )
    ):
        for index in range(3):
            ui.element("span").classes(
                "is-done" if index < stage else "is-now" if index == stage else ""
            )
    with ui.element("ol").classes("ac-setup-list"):
        for index, name in enumerate(SETUP_STEPS):
            number = f"0{index + 1}"
            if index == stage:
                with ui.element("li").classes("ac-setup-now").props('aria-current="step"'):
                    with ui.row().classes("items-center no-wrap").style("gap:20px"):
                        ui.label(number).classes("ac-step-number").style("width:28px")
                        ui.label(name).classes("ac-setup-name")
                        ui.label("Now").classes("ac-small font-semibold")
                    if stage == 0:
                        ui.label(SETUP_UPLOAD_TEXT).classes("ac-soft ac-setup-indent")
                        button("Upload your papers", href="/upload", fit=True).classes(
                            "ac-setup-indent"
                        )
                    else:
                        found = found_sentence(draft.items) if draft else ""
                        ui.label(f"{found} {SETUP_CHECK_TEXT}".strip()).classes(
                            "ac-soft ac-setup-indent"
                        )
                        button("Check what we found", href="/confirm", fit=True).classes(
                            "ac-setup-indent"
                        )
                continue
            with ui.element("li").classes("ac-setup-row"):
                ui.label(number).classes("ac-mono").style("width:28px;font-size:0.85rem")
                ui.label(name).classes("ac-setup-name")
                if index < stage:
                    with ui.row().classes("items-center gap-1").style("color:var(--accent)"):
                        ui.icon("check").classes("text-base")
                        ui.label("Done").classes("font-semibold").style("font-size:0.92rem")
                else:
                    ui.label("After step 2" if index == 2 else "Next").style("font-size:0.92rem")
    if stage == 1:
        button("Upload different papers", kind="ghost", href="/upload", fit=True)
    await invitations(token)
    helping(me)


async def aide_home(me: Me, token: str | None) -> None:
    """Someone who only helps a patient: their invitations and the schedules they may see."""
    first_name = me.user.display_name.split(" ")[0]
    with ui.column().classes("gap-2"):
        ui.label(f"Hi {first_name}").classes("ac-title")  # plain text: escaped
        ui.label("You are signed in as a helper (aide).").classes("ac-lead")
    await invitations(token)
    helping(me)
    if not helps_with(me.patients):
        ui.label(
            "When a patient invites you, their invitation appears here. "
            "You can then see their medicine schedule."
        ).classes("ac-soft")


async def invitations(token: str | None) -> None:
    """Invitations to help someone as an aide, each with an Accept button (ADR-0060)."""
    try:
        pending = await backend.pending_invites(token)
    except (NotSignedIn, BackendUnavailable):
        return  # the home page still works without them
    for invite in pending:
        with ui.column().classes("ac-card w-full gap-3"):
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

            button(ACCEPT_BUTTON, on_click=accept, fit=True)


def helping(me: Me) -> None:
    """The people this person helps as an aide, each linking to that person's schedule."""
    helped = helps_with(me.patients)
    if not helped:
        return
    with ui.column().classes("ac-card w-full gap-3"):
        ui.label(HELPING_TITLE).classes("ac-h2")
        ui.label(HELPING_NOTE).classes("ac-small")
        for patient in helped:
            name = patient.owner_name or "Someone"
            button(
                f"{name}'s schedule", kind="soft", href=f"/schedule?patient={patient.id}", fit=True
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
