"""The Today rail beside Ask: the day's doses on a timeline, the next visit, the 911 signs and the
care team (ADR-0068).

Everything here is built by code from the confirmed papers, the patient's chosen reminder times and
their own dose reports. Logging a dose keeps the existing two steps (ADR-0029, ADR-0031): "Mark
taken" runs the backend's preview, which passes the safety gate, and nothing is stored until the
patient presses Save. Undo deletes the report again."""

from contextlib import suppress
from datetime import UTC, date, datetime, timedelta

from nicegui import ui

from ui.api_client import (
    BackendUnavailable,
    EntryPreview,
    NotSignedIn,
    Rejected,
    Schedule,
    Summary,
    VisitPrep,
)
from ui.backend import backend
from ui.components.basics import alert, labelled
from ui.content import (
    CALL_911_TITLE,
    CANCEL,
    CARE_TEAM_TITLE,
    DOSE_FAILED,
    EMERGENCY_BANNER,
    LAST_VISIT_TITLE,
    MARK_TAKEN,
    NEXT_VISIT_TITLE,
    NO_VISIT,
    PREPARE_VISIT,
    SAVE_TAKEN,
    SEE_SCHEDULE,
    SEE_SUMMARY,
    TODAY_NO_PROFILE,
    TODAY_NO_TIMES,
    UNDO,
    VISIT_PASSED,
    care_team_contacts,
    clock_label,
    confirm_dose_text,
    date_tile,
    dose_marks,
    local_clock,
    medicine_title,
    next_visit,
    taken_word,
    tel_href,
    timeline_share,
    visit_when_text,
    warning_lines,
)

# The browser's clock, a few seconds back so a server with a slightly slow clock never sees a
# report "from the future" (the backend refuses those).
NOW_JS = "new Date(Date.now() - 5000).toISOString()"
OFFSET_JS = "new Date().getTimezoneOffset()"
PHONE_SVG = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 '
    '0 1 2-2z"/></svg>'
)


class TodayRail:
    """What the rail shows; it redraws itself after a dose is marked or undone."""

    def __init__(
        self,
        token: str | None,
        patient_id: str,
        summary: Summary,
        schedule: Schedule | None,
        visit_prep: VisitPrep | None,
    ) -> None:
        self.token = token
        self.patient_id = patient_id
        self.summary = summary
        self.schedule = schedule
        self.visit_prep = visit_prep
        self.offset_minutes = 0  # UTC until the browser says otherwise
        # The page's own connection. The rail's buttons are redrawn while a dose is saved, so the
        # code after a tap must not rely on the tapped button still being on the page.
        self.client = ui.context.client
        self.pending: tuple[str, EntryPreview] | None = None  # (item ID, preview) awaiting Save
        self.busy = False
        self.problem: str | None = None

    # --- time ---

    def now_local(self) -> datetime:
        return datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=self.offset_minutes)

    def today(self) -> date:
        return self.now_local().date()

    async def learn_time_zone(self) -> None:
        offset = await self.client.run_javascript(OFFSET_JS, timeout=5.0)
        if isinstance(offset, int | float) and -24 * 60 < offset < 24 * 60:
            self.offset_minutes = int(offset)
            self.render.refresh()

    # --- dose reports ---

    async def _reload(self) -> None:
        # On a failure the rail keeps what it had; the next page load tries again.
        with suppress(BackendUnavailable, NotSignedIn):
            self.visit_prep = await backend.get_visit_prep(self.token, self.patient_id)

    async def mark_taken(self, item_id: str) -> None:
        if self.visit_prep is None or self.busy:
            return
        self.busy, self.problem = True, None
        self.render.refresh()
        try:
            occurred_at = await self.client.run_javascript(NOW_JS, timeout=5.0)
            preview = await backend.preview_memory(
                self.token,
                self.patient_id,
                {
                    "profile_version_id": self.visit_prep.profile_version_id,
                    "kind": "DOSE",
                    "occurred_at": occurred_at,
                    "medicine_item_id": item_id,
                    "dose_status": "TAKEN",
                },
            )
            self.pending = (item_id, preview)
        except NotSignedIn:
            self.client.run_javascript("window.location.assign('/')")
        except Rejected as error:
            self.problem = str(error)
        except (BackendUnavailable, TimeoutError):
            self.problem = DOSE_FAILED
        self.busy = False
        self.render.refresh()

    async def save_pending(self) -> None:
        if self.pending is None or self.busy:
            return
        _, preview = self.pending
        self.busy, self.problem = True, None
        self.render.refresh()
        try:
            await backend.save_memory(
                self.token,
                self.patient_id,
                "doses",
                {**preview.entry, "preview_token": preview.preview_token},
            )
            self.pending = None
        except NotSignedIn:
            self.client.run_javascript("window.location.assign('/')")
        except Rejected as error:
            self.problem, self.pending = str(error), None
        except BackendUnavailable:
            self.problem = DOSE_FAILED
        await self._reload()
        self.busy = False
        self.render.refresh()

    def cancel_pending(self) -> None:
        self.pending, self.problem = None, None
        self.render.refresh()

    async def undo(self, entry_id: str) -> None:
        if self.busy:
            return
        self.busy, self.problem = True, None
        self.render.refresh()
        try:
            await backend.delete_memory(self.token, self.patient_id, entry_id)
        except NotSignedIn:
            self.client.run_javascript("window.location.assign('/')")
        except (Rejected, BackendUnavailable):
            self.problem = DOSE_FAILED
        await self._reload()
        self.busy = False
        self.render.refresh()

    # --- drawing ---

    @ui.refreshable_method
    def render(self) -> None:
        self._today_card()
        self._visit_card()
        self._sos_card()
        self._care_team_card()

    def _today_card(self) -> None:
        daily = self.schedule.daily if self.schedule else []
        doses = self.visit_prep.doses if self.visit_prep else []
        today = self.today()
        marks = dose_marks(daily, doses, today, self.offset_minutes)
        with ui.element("section").classes("ac-rail-card").props('aria-label="Today"'):
            with ui.element("div").classes("ac-rail-head"):
                ui.html("<h2>Today</h2>", sanitize=False)
                ui.label(f"{today.strftime('%a, %b')} {today.day}").classes("ac-small")
            if daily:
                self._timeline(daily, marks)
            else:
                ui.label(TODAY_NO_TIMES).classes("ac-small")
            if self.problem:
                alert(self.problem)
            allowed = {m.item_id for m in self.visit_prep.medicines} if self.visit_prep else set()
            for index, slot in enumerate(daily):
                with ui.element("div").classes("ac-dose-slot"):
                    ui.label(f"{clock_label(slot.time)} · {slot.label}").classes(
                        "ac-dose-slot-title"
                    )
                    for line in slot.medicines:
                        self._dose_row(index, line, marks, allowed)
            if daily and self.visit_prep is None:
                ui.label(TODAY_NO_PROFILE).classes("ac-small")
            ui.link(SEE_SCHEDULE, "/schedule").classes("ac-rail-link")

    def _timeline(self, daily, marks: dict) -> None:
        now = self.now_local()
        now_share = timeline_share(f"{now.hour:02d}:{now.minute:02d}")
        points = []
        for index, slot in enumerate(daily):
            share = timeline_share(slot.time)
            if share is None:
                continue
            done = all((index, line.item_id) in marks for line in slot.medicines)
            points.append((share, done, slot))
        taken = sum(1 for _, done, _ in points if done)
        summary_words = f"Your day: {taken} of {len(points)} reminder times done"
        if now_share is not None:
            summary_words += f". It is now about {clock_label(f'{now.hour:02d}:00')}."
        timeline = labelled(
            ui.element("div").classes("ac-timeline").props('role="img"'), summary_words
        )
        with timeline:
            with ui.element("div").classes("ac-timeline-track"):
                ui.element("span").classes("ac-timeline-line")
                if now_share is not None:
                    ui.element("span").classes("ac-timeline-done").style(
                        f"width:{now_share * 100:.1f}%"
                    )
                for share, done, _ in points:
                    ui.element("span").classes(
                        "ac-timeline-dot" + (" is-done" if done else "")
                    ).style(f"left:{share * 100:.1f}%")
                if now_share is not None:
                    ui.element("span").classes("ac-timeline-now").style(
                        f"left:{now_share * 100:.1f}%"
                    )
            with ui.element("div").classes("ac-timeline-labels"):
                ui.label("6 AM").style("left:0")
                if now_share is not None and 0.12 < now_share < 0.88:
                    ui.label("Now").style(
                        f"left:calc({now_share * 100:.1f}% - 14px);color:var(--ink)"
                    )
                ui.label("12 AM").style("right:0")

    def _dose_row(self, index: int, line, marks: dict, allowed: set[str]) -> None:
        entry = marks.get((index, line.item_id))
        name = medicine_title(line.name, line.dose)
        pending_here = self.pending is not None and self.pending[0] == line.item_id and not entry
        with ui.element("div").classes("ac-dose-row" + (" is-taken" if entry else "")):
            with ui.column().classes("gap-0").style("min-width:0"):
                ui.label(name).classes("ac-dose-name")
                if line.instruction_quote or line.how_often:
                    ui.label(line.instruction_quote or line.how_often).classes("ac-small")
                if entry is not None:
                    clock = local_clock(entry.occurred_at, self.offset_minutes)
                    ui.label(taken_word(entry.dose_status, clock)).classes(
                        "ac-dose-when" + (" is-missed" if entry.dose_status == "MISSED" else "")
                    )
            if entry is not None:
                undo = ui.button(UNDO, color=None, on_click=lambda e=entry.id: self.undo(e))
                labelled(
                    undo.props("unelevated no-caps").classes("ac-take is-line"), f"Undo: {name}"
                )
                undo.set_enabled(not self.busy)
            elif line.item_id in allowed and not pending_here:
                take = ui.button(
                    MARK_TAKEN, color=None, on_click=lambda i=line.item_id: self.mark_taken(i)
                )
                labelled(take.props("unelevated no-caps").classes("ac-take"), f"Mark taken: {name}")
                take.set_enabled(not self.busy)
        if pending_here:
            _, preview = self.pending
            with ui.element("div").classes("ac-dose-confirm").props('role="status"'):
                if preview.tier == 1:
                    alert(preview.message)  # the fixed emergency words, exactly as given
                elif preview.tier == 2:
                    ui.label(preview.message).classes("ac-note")
                ui.label(confirm_dose_text(name)).classes("font-semibold")
                with ui.row().classes("gap-2"):
                    ui.button(SAVE_TAKEN, color=None, on_click=self.save_pending).props(
                        "unelevated no-caps"
                    ).classes("ac-take").set_enabled(not self.busy)
                    ui.button(CANCEL, color=None, on_click=self.cancel_pending).props(
                        "unelevated no-caps"
                    ).classes("ac-take is-line")

    def _visit_card(self) -> None:
        follow_ups = self.schedule.follow_ups if self.schedule else []
        visit, passed = next_visit(follow_ups, self.today())
        with ui.element("section").classes("ac-rail-card is-row").props('aria-label="Next visit"'):
            tile = date_tile((visit.date or visit.papers_date) if visit else None)
            with ui.element("div").classes("ac-date-tile" + ("" if tile else " is-unknown")):
                if tile:
                    ui.label(tile[0]).classes("ac-date-tile-month")
                    ui.label(tile[1]).classes("ac-date-tile-day")
                else:
                    ui.label("?").classes("ac-date-tile-day")
            with ui.column().classes("gap-0").style("min-width:0"):
                ui.label(LAST_VISIT_TITLE if passed else NEXT_VISIT_TITLE).classes("ac-rail-title")
                if visit is None:
                    ui.label(NO_VISIT).classes("ac-small")
                    return
                ui.label(visit.what).classes("font-semibold").style("overflow-wrap:anywhere")
                ui.label(visit_when_text(visit)).classes("ac-small")
                if passed:
                    ui.label(VISIT_PASSED).classes("ac-small").style("color:var(--note-text)")
                else:
                    ui.link(PREPARE_VISIT, "/visit-prep").classes("ac-rail-link")

    def _sos_card(self) -> None:
        signs = warning_lines(self.summary)
        with ui.element("section").classes("ac-rail-card").props('aria-label="Call 911 if"'):
            with ui.element("div").classes("ac-rail-title is-sos"):
                ui.element("span").classes("ac-dot").style(
                    "width:8px;height:8px;border-radius:50%;background:var(--danger)"
                )
                ui.label(CALL_911_TITLE)
            if not signs:
                ui.label(EMERGENCY_BANNER).classes("ac-small")
                return
            with ui.element("ul").classes("ac-sos-list"):
                for sign in signs[:4]:
                    with ui.element("li"):
                        ui.icon("warning_amber")
                        ui.label(sign)  # plain text: escaped
            if len(signs) > 4:
                ui.link(SEE_SUMMARY, "/summary").classes("ac-rail-link")

    def _care_team_card(self) -> None:
        contacts = care_team_contacts(self.summary)
        if not contacts:
            return
        contact = contacts[0]
        href = tel_href(contact.phone)
        with (
            ui.element("section")
            .classes("ac-rail-card is-row")
            .style("justify-content:space-between;align-items:center")
            .props('aria-label="Your care team"')
        ):
            with ui.column().classes("gap-0").style("min-width:0"):
                ui.label(CARE_TEAM_TITLE).classes("ac-rail-title")
                ui.label(contact.name).classes("font-semibold")
                if href:
                    ui.link(contact.phone, href).classes("ac-phone")
                else:
                    ui.label(contact.phone).classes("ac-small")
                if contact.hours:
                    ui.label(contact.hours).classes("ac-small")
            if href:
                with labelled(
                    ui.link(target=href).classes("ac-call-round"), f"Call {contact.name}"
                ):
                    ui.html(PHONE_SVG, sanitize=False)


def today_rail(
    token: str | None,
    patient_id: str,
    summary: Summary,
    schedule: Schedule | None,
    visit_prep: VisitPrep | None,
) -> TodayRail:
    """Draw the rail, then switch its clock to the browser's time zone once the page connects."""
    rail = TodayRail(token, patient_id, summary, schedule, visit_prep)
    rail.render()
    ui.timer(0.1, rail.learn_time_zone, once=True)
    return rail
