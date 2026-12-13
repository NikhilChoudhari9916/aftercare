"""Ask: a patient's home once the papers are confirmed (ADR-0068, mockup docs/ui-mockup/).

The conversation fills the page; beside it a rail shows Today (doses, next visit, 911 signs, care
team) or, after a source tag is picked, the lines of the papers that answer used. The backend
decides every word of a reply; this page only chooses the frame around it: an emergency card, a
care-team card, a normal answer, or a "not answered from your papers" card that points somewhere
useful instead of ending the conversation."""

import asyncio
import json
from collections.abc import Awaitable, Callable

from fastapi import Request
from nicegui import ui

from ui.api_client import (
    Answer,
    BackendUnavailable,
    Draft,
    Me,
    NotSignedIn,
    PatientRef,
    Rejected,
    Schedule,
    Summary,
    VisitPrep,
)
from ui.backend import backend, session_token
from ui.components.basics import button, chip, labelled
from ui.components.shell import app_shell
from ui.components.today import PHONE_SVG, TodayRail, today_rail
from ui.content import (
    AGENT_TRAIL_LABEL,
    ASK_DISCLAIMER,
    ASK_EMPTY_LEAD,
    ASK_EXAMPLES,
    ASK_PLACEHOLDER,
    ASK_TOPICS,
    ASK_UNAVAILABLE,
    ASK_WAITING_SHORT,
    BACK_TO_TODAY,
    EMERGENCY_BANNER,
    GAP_CHIP,
    GAP_HINT,
    GLANCE_DETAILS,
    MAX_QUESTION_CHARS,
    NEW_PAPERS_PENDING,
    PAGE_NOTE,
    READ_ALOUD,
    SCHEDULE_TODAY_NOTE,
    SCHEDULE_TODAY_TITLE,
    STATUS_WORDS,
    WHAT_CHANGED_TITLE,
    agent_trail_text,
    answer_html,
    ask_about_question,
    ask_greeting,
    asks_what_to_take_when,
    care_team_contacts,
    citation_kinds,
    citation_labels,
    citation_urls,
    clock_label,
    glance_heading,
    medicine_card_chip,
    medicine_title,
    papers_chip_text,
    reminder_medicine_text,
    reply_kind,
    source_title,
    spoken_text,
    tel_href,
    what_changed,
)
from ui.layout import show_not_confirmed, show_server_down, signed_in_owner

# The question box is a plain browser text area: it is read and cleared in one step, so a question
# is never sent twice and never left behind.
BOX_ID = "ask-box"
COUNT_ID = "ask-count"
READ_AND_CLEAR_JS = (
    "(() => { const box = document.getElementById('" + BOX_ID + "'); "
    "const text = box ? box.value : ''; "
    "if (box) { box.value = ''; box.style.height = ''; box.focus(); } "
    "const count = document.getElementById('" + COUNT_ID + "'); "
    "if (count) { count.textContent = '0 / " + str(MAX_QUESTION_CHARS) + "'; } "
    "return text; })()"
)
# Runs in the browser only: grows the box with its text and updates the counter. No server event.
INPUT_JS = (
    "(e) => { const box = e.target; box.style.height = 'auto'; "
    "box.style.height = Math.min(box.scrollHeight, 200) + 'px'; "
    "const count = document.getElementById('" + COUNT_ID + "'); "
    "if (count) { count.textContent = box.value.length + ' / " + str(MAX_QUESTION_CHARS) + "'; } }"
)
# Enter sends; Shift+Enter makes a new line; nothing is sent while an accent is being composed.
ENTER_JS = (
    "(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) "
    "{ e.preventDefault(); emit(); } }"
)
# A tap (or Enter) on a highlighter tag sends only that tag's source ID to the server.
CITE_CLICK_JS = (
    "(e) => { const t = e.target.closest('[data-cite]'); if (t) { emit(t.dataset.cite); } }"
)
CITE_KEY_JS = (
    "(e) => { if (e.key !== 'Enter' && e.key !== ' ') return; "
    "const t = e.target.closest('[data-cite]'); "
    "if (t) { e.preventDefault(); emit(t.dataset.cite); } }"
)
SPEAKER_SVG = (
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16 9a4 4 0 0 1 0 6"/></svg>'
)
PAPERS_ICON = (
    '<span aria-hidden="true" '
    'style="position:relative;width:22px;height:24px;display:inline-block">'
    '<span style="position:absolute;left:4px;top:0;width:16px;height:20px;border-radius:2px;'
    'border:1px solid #B9B2A3;background:#FFF"></span>'
    '<span style="position:absolute;left:0;top:4px;width:16px;height:20px;border-radius:2px;'
    'border:1px solid #191C1B;background:#FFF"></span>'
    '<span style="position:absolute;left:3px;top:13px;width:10px;height:3px;background:#F2D865">'
    "</span></span>"
)


def read_aloud_js(text: str) -> str:
    """The browser's own voice. The words travel as a JSON string, never as code."""
    return (
        "(() => { const voice = window.speechSynthesis; if (!voice) { return false; } "
        "voice.cancel(); const words = new SpeechSynthesisUtterance("
        + json.dumps(text)
        + "); words.rate = 0.95; voice.speak(words); return true; })()"
    )


def emergency_strip() -> None:
    """Always at the top of the conversation, and it stays in view while the thread scrolls."""
    with ui.element("div").classes("ac-emergency-strip").props('role="note"'):
        with ui.element("span").classes("ac-emergency-text"):
            ui.element("span").classes("ac-dot")
            ui.label(EMERGENCY_BANNER)
        ui.link("Call 911", "tel:911").classes("ac-call-911")


class AskWorkspace:
    """One patient's conversation and the rail beside it."""

    def __init__(
        self,
        token: str | None,
        patient: PatientRef,
        summary: Summary,
        schedule: Schedule | None,
        visit_prep: VisitPrep | None,
    ) -> None:
        self.token = token
        self.patient = patient
        self.summary = summary
        self.schedule = schedule
        self.visit_prep = visit_prep
        self.busy = False
        self.welcome: ui.element | None = None
        self.thread: ui.element | None = None
        # The rail shows Today, or the lines one answer used: (answer, index of the picked line).
        self.page: tuple[Answer, int] | None = None
        self.today: TodayRail | None = None  # kept, so a dose marked a moment ago stays marked

    # --- asking ---

    async def send(self, text: str) -> None:
        asked = text.strip()[:MAX_QUESTION_CHARS]
        if not asked or self.busy or self.thread is None:
            return
        self.busy = True
        # Everything below runs inside the thread, which stays on the page: a suggestion button
        # that started this is deleted with the welcome block, and NiceGUI would lose the page.
        with self.thread:
            if self.welcome is not None:
                self.welcome.delete()
                self.welcome = None
            bubble = ui.label(asked).classes("ac-q fade-up")  # plain text: escaped
            waiting = self._waiting()
            ui.run_javascript(f"getHtmlElement({bubble.id}).scrollIntoView({{block: 'start'}})")
            answer: Answer | None = None
            problem: str | None = None
            try:
                answer = await backend.ask(self.token, self.patient.id, asked)
            except NotSignedIn:
                ui.navigate.to("/")
                return
            except Rejected as error:
                problem = str(error)  # the backend's own words, such as the busy reply
            except BackendUnavailable:
                problem = ASK_UNAVAILABLE
            finally:
                waiting.delete()
                self.busy = False
            if answer is not None:
                self._reply(asked, answer)
            elif problem:
                with ui.element("div").classes("ac-reply is-gap").props('role="alert"'):
                    ui.label(problem)

    async def send_typed(self) -> None:
        if self.busy:
            return
        typed = await ui.run_javascript(READ_AND_CLEAR_JS, timeout=5.0)
        await self.send(str(typed or ""))

    def _waiting(self) -> ui.element:
        with ui.element("div").classes("ac-waiting").props('role="status"') as waiting:
            with ui.element("span").classes("ac-waiting-dots").props('aria-hidden="true"'):
                for _ in range(3):
                    ui.element("span")
            ui.label(ASK_WAITING_SHORT)
        return waiting

    # --- one reply ---

    def _reply(self, asked: str, answer: Answer) -> None:
        kind = reply_kind(answer.outcome, answer.tier)
        with (
            ui.element("article").classes(f"ac-reply is-{kind} fade-up").props('aria-live="polite"')
        ):
            if kind == "emergency":
                chip("Call 911", "CALL_911").style("background:#FFFFFF;color:#8C1D15")
                # The fixed emergency words, exactly as the backend sent them.
                ui.html(answer_html(answer.answer, {}), sanitize=False).classes("ac-answer")
                ui.link("Call 911", "tel:911").classes("ac-reply-911")
                return
            if kind == "gap":
                chip(GAP_CHIP, "CALL_CARE_TEAM")
            elif kind == "care_team":
                chip("Call your care team", "CALL_CARE_TEAM")
            body = ui.html(
                answer_html(
                    answer.answer,
                    citation_labels(answer.citations),
                    citation_kinds(answer.citations),
                    citation_urls(answer.citations),
                ),
                sanitize=False,
            ).classes("ac-answer")
            body.on(
                "click", lambda e, a=answer: self.open_source(a, e.args), js_handler=CITE_CLICK_JS
            )
            body.on(
                "keydown", lambda e, a=answer: self.open_source(a, e.args), js_handler=CITE_KEY_JS
            )
            trail = agent_trail_text(answer.agents)
            if trail:
                with (
                    ui.row()
                    .classes("ac-trail items-center gap-1 no-wrap")
                    .props(f'aria-label="{AGENT_TRAIL_LABEL}"')
                ):
                    ui.icon("hub").classes("ac-small")
                    ui.label(trail).classes("ac-small")
            if kind == "care_team":
                self._call_team()
            if kind == "gap":
                ui.label(GAP_HINT).classes("ac-reply-hint")
                with ui.row().classes("gap-2"):
                    button("Open Summary", kind="soft", href="/summary", fit=True)
                    button("Open Schedule", kind="soft", href="/schedule", fit=True)
            if kind in ("gap", "answer") and asks_what_to_take_when(asked):
                self._schedule_today()
            if answer.evidence:
                # One link per page: the page view shows every line this answer used on it.
                first_on_page: dict[int, int] = {}
                for index, passage in enumerate(answer.evidence):
                    first_on_page.setdefault(passage.page, index)
                with ui.element("div").classes("ac-sources"):
                    for page, index in first_on_page.items():
                        ui.button(
                            source_title(page),
                            icon="chevron_right",
                            color=None,
                            on_click=lambda a=answer, i=index: self.show_page(a, i),
                        ).props("flat no-caps align=left").classes("ac-source-link")
            with ui.element("div").classes("ac-reply-tools"):
                with ui.element("div").classes("ac-follows"):
                    for question in answer.followups:
                        ui.button(
                            question, color=None, on_click=lambda q=question: self.send(q)
                        ).props("flat no-caps").classes("ac-follow")
                words = spoken_text(answer.answer)
                with (
                    ui.button(
                        color=None, on_click=lambda w=words: ui.run_javascript(read_aloud_js(w))
                    )
                    .props("flat no-caps")
                    .classes("ac-quiet")
                ):
                    ui.html(SPEAKER_SVG, sanitize=False)
                    ui.label(READ_ALOUD).classes("q-ml-sm")

    def _call_team(self) -> None:
        contacts = care_team_contacts(self.summary)
        if not contacts or not tel_href(contacts[0].phone):
            return
        contact = contacts[0]
        call = ui.link(target=tel_href(contact.phone)).classes("ac-call-team")
        with labelled(call, f"Call {contact.name}"):
            ui.html(f'<span class="ac-call-icon">{PHONE_SVG}</span>', sanitize=False)
            ui.label(f"{contact.name} · {contact.phone}")  # plain text: escaped

    def _schedule_today(self) -> None:
        """A time question ("what do I take at 6pm?") also gets today's schedule, built by code
        from the confirmed papers and the patient's chosen times, never by the model."""
        daily = self.schedule.daily if self.schedule else []
        if not daily:
            return
        with ui.element("div").classes("ac-schedule-mini"):
            ui.label(SCHEDULE_TODAY_TITLE).classes("font-semibold")
            for slot in daily:
                names = "; ".join(reminder_medicine_text(m) for m in slot.medicines)
                ui.label(f"{clock_label(slot.time)} · {slot.label}: {names}")
            ui.label(SCHEDULE_TODAY_NOTE).classes("ac-small")

    # --- the rail ---

    def open_source(self, answer: Answer, source_id: object) -> None:
        if not isinstance(source_id, str):
            return
        for index, passage in enumerate(answer.evidence):
            if passage.id == source_id:
                self.show_page(answer, index)
                return
        page = next((c.page for c in answer.citations if c.id == source_id), None)
        for index, passage in enumerate(answer.evidence):
            if page is not None and passage.page == page:
                self.show_page(answer, index)
                return

    def show_page(self, answer: Answer, index: int) -> None:
        if 0 <= index < len(answer.evidence):
            self.page = (answer, index)
            self.rail.refresh()

    def back_to_today(self) -> None:
        self.page = None
        self.rail.refresh()

    @ui.refreshable_method
    def rail(self) -> None:
        if self.page is None:
            with ui.element("aside").classes("ac-side").props('aria-label="Today"'):
                if self.today is None:
                    self.today = today_rail(
                        self.token, self.patient.id, self.summary, self.schedule, self.visit_prep
                    )
                else:
                    self.today.render()
            return
        answer, index = self.page
        passage = answer.evidence[index]
        with ui.element("aside").classes("ac-side is-page") as side:
            labelled(side, source_title(passage.page))
            with ui.element("div").classes("ac-page-head"):
                ui.button(
                    BACK_TO_TODAY, icon="chevron_left", color=None, on_click=self.back_to_today
                ).props("flat no-caps").classes("ac-quiet")
                with ui.row().classes("items-center gap-1 no-wrap"):
                    previous = (
                        ui.button(
                            icon="chevron_left",
                            color=None,
                            on_click=lambda: self.show_page(answer, index - 1),
                        )
                        .props("flat round")
                        .classes("ac-page-nav")
                    )
                    labelled(previous, "Previous line")
                    previous.set_enabled(index > 0)
                    ui.label(f"{index + 1} / {len(answer.evidence)}").classes("ac-mono ac-small")
                    following = (
                        ui.button(
                            icon="chevron_right",
                            color=None,
                            on_click=lambda: self.show_page(answer, index + 1),
                        )
                        .props("flat round")
                        .classes("ac-page-nav")
                    )
                    labelled(following, "Next line")
                    following.set_enabled(index < len(answer.evidence) - 1)
            with ui.element("figure").classes("ac-page-figure"):
                ui.label(f"FROM YOUR PAPERS · PAGE {passage.page}").classes("ac-page-caption")
                for other in answer.evidence:
                    if other.page != passage.page:
                        continue
                    selected = other is passage
                    line = ui.label(other.text).classes(  # plain text: escaped
                        "ac-page-line" + (" is-selected" if selected else "")
                    )
                    if selected:
                        ui.run_javascript(
                            f"getHtmlElement({line.id})?.scrollIntoView({{block: 'nearest'}})"
                        )
            ui.label(PAGE_NOTE).classes("ac-small")

    # --- the page ---

    def welcome_block(self, me: Me) -> None:
        with ui.element("div").classes("ac-welcome") as welcome:
            with ui.column().classes("gap-3"):
                ui.label(ask_greeting(me.user.display_name)).classes("ac-hello")
                ui.label(ASK_EMPTY_LEAD).classes("ac-lead")
                with ui.element("div").classes("ac-doc-chip"):
                    ui.html(PAPERS_ICON, sanitize=False)
                    ui.label(papers_chip_text(self.summary.confirmed_at))
            self._glance()
            with (
                ui.element("nav")
                .classes("ac-suggestions")
                .props('aria-label="Suggested questions"')
            ):
                for question in ASK_EXAMPLES:
                    ui.button(question, color=None, on_click=lambda q=question: self.send(q)).props(
                        "flat no-caps icon-right=arrow_forward"
                    ).classes("ac-suggestion")
        self.welcome = welcome

    def _glance(self) -> None:
        """The Summary, folded into the home (ADR-0077): each medicine with its status, what
        changed, and a link to every detail. Built from the same Summary the page shows."""
        medicines = self.summary.medicines
        if not medicines:
            return
        changes = what_changed(medicines)
        with ui.expansion(glance_heading(len(medicines), len(changes)), icon="description").classes(
            "ac-card ac-glance w-full"
        ):
            with ui.element("div").classes("ac-list-rows w-full"):
                for medicine in medicines:
                    with ui.element("div").classes("ac-list-row"):
                        with ui.column().classes("gap-0").style("min-width:0"):
                            ui.label(medicine_title(medicine.name, medicine.dose)).classes(
                                "font-semibold"
                            )
                            if medicine.instruction_quote or medicine.how_often:
                                ui.label(medicine.instruction_quote or medicine.how_often).classes(
                                    "ac-small"
                                )
                        words = medicine_card_chip(medicine.status, medicine.as_needed)
                        if words:
                            chip(*words)
            if changes:
                ui.label(WHAT_CHANGED_TITLE).classes("font-bold")
                for name, status, note in changes:
                    line = f"{name}: {STATUS_WORDS.get(status, status.lower())}"
                    ui.label(f"{line}. {note}" if note else f"{line}.").classes("ac-small")
            button(GLANCE_DETAILS, kind="ghost", href="/summary", fit=True)

    def composer(self) -> None:
        with ui.element("div").classes("ac-composer-wrap"):
            with ui.element("div").classes("ac-composer"):
                ui.html(
                    f'<label for="{BOX_ID}" class="sr-only" style="position:absolute;width:1px;'
                    'height:1px;overflow:hidden;clip:rect(0 0 0 0)">Your question</label>',
                    sanitize=False,
                )
                box = ui.element("textarea").props(
                    f"id={BOX_ID} rows=1 maxlength={MAX_QUESTION_CHARS} autocomplete=off "
                    f'placeholder="{ASK_PLACEHOLDER}"'
                )
                box.on("input", js_handler=INPUT_JS)
                box.on("keydown", self.send_typed, js_handler=ENTER_JS)
                with ui.element("div").classes("ac-composer-side"):
                    ui.label(f"0 / {MAX_QUESTION_CHARS}").classes("ac-count").props(
                        f"id={COUNT_ID}"
                    )
                    send = (
                        ui.button(icon="arrow_upward", color=None, on_click=self.send_typed)
                        .props("unelevated round")
                        .classes("ac-send")
                    )
                    labelled(send, "Send question")
            ui.label(ASK_DISCLAIMER).classes("ac-disclaimer")


async def ask_workspace(
    request: Request,
    me: Me,
    patient: PatientRef,
    summary: Summary,
    *,
    about: int | None = None,
    topic: str | None = None,
    extras: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """The Ask home. `extras` draws invitations (for someone who is also an aide) above the chat."""
    token = session_token(request)
    # Fetched together: none needs another, and a failure only hides its own part of the page.
    schedule, draft, visit_prep = await asyncio.gather(
        backend.get_schedule(token, patient.id),
        backend.get_draft(token, patient.id),
        backend.get_visit_prep(token, patient.id),
        return_exceptions=True,
    )
    schedule = schedule if isinstance(schedule, Schedule) else None
    visit_prep = visit_prep if isinstance(visit_prep, VisitPrep) else None
    newer_papers = isinstance(draft, Draft) and draft.status == "DRAFT"
    workspace = AskWorkspace(token, patient, summary, schedule, visit_prep)

    with app_shell(me, wide=True, active="/"):
        with ui.element("div").classes("ac-workspace"):
            with ui.element("section").classes("ac-chat").props('aria-label="Ask a question"'):
                emergency_strip()
                if extras is not None:
                    await extras()
                if newer_papers:
                    with ui.element("div").classes("ac-new-papers").props('role="status"'):
                        ui.label(NEW_PAPERS_PENDING)
                        button("Check them", kind="soft", href="/confirm", fit=True)
                workspace.thread = (
                    ui.element("div").classes("ac-thread").props('aria-live="polite"')
                )
                with workspace.thread:
                    workspace.welcome_block(me)
                workspace.composer()
            workspace.rail()

    if about is not None and 0 <= about < len(summary.medicines):
        medicine = summary.medicines[about]
        if medicine.status not in ("STOPPED", "PAUSED"):
            # Sent for the patient who tapped "Ask what it's for" on a medicine card.
            ui.timer(0.3, lambda: workspace.send(ask_about_question(medicine.name)), once=True)
    elif topic in ASK_TOPICS:
        # Only a fixed question is sent, such as the diet agent's from Recommendations; nothing
        # typed into the address reaches the backend.
        question = ASK_TOPICS[topic]
        ui.timer(0.3, lambda: workspace.send(question), once=True)


@ui.page("/ask")
async def ask_page(request: Request, about: int | None = None, topic: str | None = None) -> None:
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
        show_not_confirmed(me, patient, "/")
        return
    await ask_workspace(request, me, patient, summary, about=about, topic=topic)
