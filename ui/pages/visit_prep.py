"""Get ready for a visit, in four steps: the papers' visits, what happened since, questions, and
what to bring. Paper quotations and the patient's own reports stay visibly separate. The backend
owns all writes."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Request
from nicegui import ui

from ui.api_client import BackendUnavailable, EntryPreview, MemoryEntry, NotSignedIn, Rejected
from ui.backend import backend, session_token
from ui.components.basics import alert, button
from ui.components.shell import app_shell
from ui.content import (
    CHECK_REPORT_TITLE,
    CLEAR_FORM,
    CONFIRM_SAVE,
    DOSE_HINT,
    HAPPENED_KINDS,
    LOCALIZE_TIMES_JS,
    PRINT_PAGE,
    QUESTION_LABEL,
    REPORT_KIND_PROMPT,
    REPORT_KINDS,
    REVIEW_REPORT,
    STEP_BRING_NOTE,
    STEP_BRING_TITLE,
    STEP_HAPPENED_NOTE,
    STEP_HAPPENED_TITLE,
    STEP_QUESTIONS_NOTE,
    STEP_QUESTIONS_TITLE,
    STEP_VISITS_NOTE,
    STEP_VISITS_TITLE,
    SUGGESTED_QUESTIONS,
    SUGGESTED_SOURCE,
    SYMPTOM_HINT,
    SYMPTOM_LABEL,
    VISIT_PREP_LEAD,
    VISIT_PREP_STEPS,
    VISIT_PREP_TITLE,
    WHEN_HINT,
    WHEN_LABEL,
    local_time_html,
)
from ui.layout import show_not_confirmed, show_server_down, signed_in_owner
from ui.theme import (
    DOSE_STATUS_COLORS,
    INK_MUTED,
    LABEL_LINE,
    REPORT_COLORS,
    REPORT_ICONS,
    TINT,
)

KINDS = REPORT_KINDS
PATHS = {"SYMPTOM": "symptoms", "DOSE": "doses", "QUESTION": "questions"}
DOSE_WORDS = {"TAKEN": "taken", "MISSED": "missed"}


def step_card(number: int, title: str, note: str, anchor: str) -> ui.column:
    """One numbered step. The caller fills it inside a `with` block."""
    card = ui.column().classes("ac-card ac-step-card w-full gap-3").props(f'id="{anchor}"')
    with card:
        with ui.element("div").classes("ac-step-head"):
            ui.label(str(number)).classes("ac-step-number")
            ui.label(title).classes("ac-h2")
        ui.label(note).classes("ac-step-note")
    return card


def small_chip(
    words: str, colors: tuple[str, str], icon: str | None = None, *, wrap: bool = False
) -> None:
    soft, ink = colors
    classes = "ac-chip is-wrap" if wrap else "ac-chip"
    with ui.element("span").classes(classes).style(f"background:{soft};color:{ink}"):
        if icon:
            ui.icon(icon).classes("text-base")
        ui.label(words)


@dataclass
class ReportForm:
    """A form whose saved entry goes through the backend's preview and confirmation."""

    edit: Callable[[MemoryEntry], Awaitable[None]]
    fill: Callable[[str], None]


@ui.page("/visit-prep")
async def visit_prep_page(request: Request) -> None:
    found = await signed_in_owner(request)
    if found is None:
        return
    me, patient = found
    token = session_token(request)
    try:
        prep = await backend.get_visit_prep(token, patient.id)
        history = await backend.get_memory(token, patient.id)
    except NotSignedIn:
        ui.navigate.to("/")
        return
    except (BackendUnavailable, Rejected):
        show_server_down()
        return
    if prep is None:
        show_not_confirmed(me, patient, "/visit-prep")
        return

    medicines = {m.item_id: m.name for m in prep.medicines}

    def report_form(kinds: dict[str, str], anchor: str) -> ReportForm:
        """The add-or-correct form for the given kinds. Logic unchanged from the single form:
        preview (the safety gate runs), then a separate confirmation before anything is saved."""
        state: dict = {
            "preview": None,
            "entry_id": None,
            "original_local": None,
            "original_time": None,
            "form_revision": 0,
        }
        first = next(iter(kinds))
        with ui.column().classes("ac-form-box w-full gap-3").props(f'id="{anchor}"'):
            if len(kinds) > 1:
                ui.label(REPORT_KIND_PROMPT).classes("font-bold")
                # Buttons, not a dropdown: no tester found the dose option inside a dropdown.
                kind = (
                    ui.toggle(kinds, value=first)
                    .props("no-caps unelevated")
                    .classes("ac-kind-toggle w-full")
                )
            else:
                kind = ui.toggle(kinds, value=first)
                kind.set_visibility(False)
            is_question = first == "QUESTION"
            text = (
                ui.textarea(QUESTION_LABEL if is_question else SYMPTOM_LABEL)
                .props("maxlength=500 outlined")
                .classes("w-full")
            )
            symptom_hint = ui.label(SYMPTOM_HINT).classes("ac-small")
            symptom_hint.set_visibility(first == "SYMPTOM")
            dose_hint = ui.label(DOSE_HINT).classes("ac-small")
            dose_hint.set_visibility(first == "SYMPTOM")
            medicine = (
                ui.select(medicines, label="Medicine from your confirmed list")
                .props("outlined")
                .classes("w-full")
            )
            dose_status = (
                ui.select(
                    {"TAKEN": "I took it", "MISSED": "I missed it"},
                    value=None,
                    label="What I report",
                )
                .props("outlined")
                .classes("w-full")
            )
            when = ui.input(WHEN_LABEL).props("type=datetime-local outlined").classes("w-full")
            when_hint = ui.label(WHEN_HINT).classes("ac-small")
            if is_question:
                when.set_visibility(False)
                when_hint.set_visibility(False)
            problem = alert("")
            problem.set_visibility(False)

            def invalidate() -> None:
                state["form_revision"] += 1
                state["preview"] = None
                pending.refresh()
                is_dose = kind.value == "DOSE"
                text.set_visibility(not is_dose)
                symptom_hint.set_visibility(kind.value == "SYMPTOM")
                dose_hint.set_visibility(kind.value == "SYMPTOM")
                medicine.set_visibility(is_dose)
                dose_status.set_visibility(is_dose)

            for field in (kind, text, medicine, dose_status, when):
                field.on_value_change(invalidate)
            medicine.set_visibility(False)
            dose_status.set_visibility(False)

            async def review() -> None:
                problem.set_visibility(False)
                state["preview"] = None
                pending.refresh()
                revision = state["form_revision"]
                try:
                    review_button.disable()
                    if kind.value == "DOSE" and (not medicine.value or not dose_status.value):
                        raise Rejected(
                            "Choose a medicine and tell me whether you took or missed it."
                        )
                    if kind.value != "DOSE" and not (text.value or "").strip():
                        raise Rejected("Please enter the report in your own words.")
                    if state["entry_id"] and when.value == state["original_local"]:
                        occurred_at = state["original_time"]
                    elif not when.value:
                        occurred_at = await ui.run_javascript("new Date().toISOString()")
                    else:
                        occurred_at = await ui.run_javascript(
                            f"new Date({json.dumps(when.value)}).toISOString()"
                        )
                    if datetime.fromisoformat(occurred_at) > datetime.now(UTC):
                        raise Rejected("Choose a time that has already happened.")
                    body = {
                        "profile_version_id": prep.profile_version_id,
                        "kind": kind.value,
                        "occurred_at": occurred_at,
                        "entry_id": state["entry_id"],
                        "text": "" if kind.value == "DOSE" else (text.value or "").strip(),
                        "medicine_item_id": medicine.value if kind.value == "DOSE" else None,
                        "dose_status": dose_status.value if kind.value == "DOSE" else None,
                    }
                    preview = await backend.preview_memory(token, patient.id, body)
                    if revision == state["form_revision"]:
                        state["preview"] = preview
                    else:
                        raise Rejected("Your entry changed. Please review it again before saving.")
                except NotSignedIn:
                    ui.navigate.to("/")
                    return
                except (Rejected, BackendUnavailable, ValueError) as error:
                    problem.set_text(
                        str(error)
                        if isinstance(error, Rejected)
                        else "I could not review that entry. Check it and try again."
                    )
                    problem.set_visibility(True)
                finally:
                    review_button.enable()
                pending.refresh()

            def start_new() -> None:
                state["entry_id"] = None
                state["original_local"] = None
                state["original_time"] = None
                kind.enable()
                text.set_value("")
                when.set_value("")
                invalidate()

            with ui.row().classes("ac-vp-actions w-full"):
                review_button = button(REVIEW_REPORT, on_click=review, icon="fact_check", fit=True)
                button(CLEAR_FORM, on_click=start_new, kind="ghost", icon="restart_alt", fit=True)

            @ui.refreshable
            def pending() -> None:
                preview: EntryPreview | None = state["preview"]
                if preview is None:
                    return
                # Its own colored box so the check step stands out from the form above it.
                with ui.column().classes("ac-check-box gap-3"):
                    ui.label(CHECK_REPORT_TITLE).classes("ac-h2")
                    alert(preview.message)
                    ui.label("Nothing is saved until you confirm.").classes("font-bold")
                    ui.label(KINDS[preview.entry["kind"]])
                    ui.label(
                        preview.entry["text"]
                        or f"{preview.medicine_name}: {preview.entry['dose_status'].lower()}"
                    )
                    ui.html(
                        "Reported time: "
                        + local_time_html(preview.entry["occurred_at"], seconds=True),
                        sanitize=False,
                    )
                    ui.run_javascript(LOCALIZE_TIMES_JS)
                    confirm = ui.checkbox(
                        "I reviewed the entry and safety message. Save this as my report."
                    )

                    async def save() -> None:
                        try:
                            await backend.save_memory(
                                token,
                                patient.id,
                                PATHS[preview.entry["kind"]],
                                {**preview.entry, "preview_token": preview.preview_token},
                            )
                        except NotSignedIn:
                            ui.navigate.to("/")
                            return
                        except (Rejected, BackendUnavailable) as error:
                            problem.set_text(
                                str(error)
                                if isinstance(error, Rejected)
                                else "Your entry could not be saved. Please try again."
                            )
                            problem.set_visibility(True)
                        else:
                            ui.navigate.to("/visit-prep")

                    button(CONFIRM_SAVE, on_click=save).bind_enabled_from(confirm, "value")

            pending()

        async def edit(entry: MemoryEntry) -> None:
            state["preview"] = None
            kind.set_value(entry.kind)
            kind.disable()
            text.set_value(entry.text)
            medicine.set_value(entry.medicine_item_id)
            dose_status.set_value(entry.dose_status or "TAKEN")
            local = await ui.run_javascript(
                "(() => { const d = new Date(" + json.dumps(entry.occurred_at) + "); "
                "return new Date(d.getTime() - d.getTimezoneOffset()*60000)"
                ".toISOString().slice(0,16); })()"
            )
            when.set_value(local)
            state["entry_id"] = entry.id
            state["original_local"] = when.value
            state["original_time"] = entry.occurred_at
            ui.notify(f'Correct the report, then press "{REVIEW_REPORT}".')
            await ui.run_javascript(
                f"document.getElementById({json.dumps(anchor)})"
                ".scrollIntoView({behavior:'smooth', block:'center'})"
            )

        def fill(words: str) -> None:
            text.set_value(words)

        return ReportForm(edit=edit, fill=fill)

    async def forget(entry_id: str | None = None) -> None:
        try:
            await backend.delete_memory(token, patient.id, entry_id)
        except NotSignedIn:
            ui.navigate.to("/")
            return
        except (Rejected, BackendUnavailable):
            ui.notify("Your reports could not be removed. Please try again.", type="negative")
        else:
            ui.navigate.to("/visit-prep")

    def confirm_forget(entry_id: str | None = None) -> None:
        with ui.dialog() as dialog, ui.card():
            ui.label(
                "Forget this report?" if entry_id else "Forget all saved reports and questions?"
            )
            ui.label("This cannot be undone. Your papers and reminder plans will stay.")
            button("Cancel", on_click=dialog.close, kind="ghost")
            button("Yes, forget", on_click=lambda: forget(entry_id))
        dialog.open()

    def report_list(
        title: str,
        entries: list[MemoryEntry],
        empty: str,
        *,
        kind: str | None,
        form: ReportForm | None,
    ) -> None:
        """Saved reports of one kind, with the kind's color down the side."""
        soft, ink, strong = REPORT_COLORS[kind] if kind else (TINT, INK_MUTED, LABEL_LINE)
        icon = REPORT_ICONS[kind] if kind else "history"
        with ui.column().classes("ac-report-list w-full gap-2").style(f"border-color:{strong}"):
            with ui.row().classes("items-center gap-2 w-full"):
                icon_box = ui.element("div").classes("ac-vp-icon")
                with icon_box.style(f"background:{soft};color:{ink}"):
                    ui.icon(icon)
                ui.label(title).classes("font-bold")
                if entries:
                    small_chip(f"{len(entries)} saved", (soft, ink))
            if not entries:
                ui.label(empty).classes("ac-small")
            for entry in entries:
                with ui.column().classes("ac-report-entry"):
                    with ui.element("span").classes("ac-report-time"):
                        ui.icon("schedule").classes("text-base")
                        ui.html(local_time_html(entry.occurred_at), sanitize=False)
                    if entry.text:
                        ui.label(entry.text).classes("ac-report-text")
                    else:
                        status = (entry.dose_status or "").upper()
                        with ui.row().classes("gap-2 items-center"):
                            ui.label(entry.medicine_name).classes("ac-report-text font-bold")
                            small_chip(
                                f"Reported {DOSE_WORDS.get(status, status.lower())}",
                                DOSE_STATUS_COLORS.get(status, (TINT, INK_MUTED)),
                                "check_circle" if status == "TAKEN" else "error_outline",
                            )
                    if entry.safety_tier == 1:
                        alert(
                            "This report triggered emergency guidance when reviewed. "
                            "If symptoms are happening now, call 911."
                        )
                    with ui.row().classes("ac-vp-actions ac-no-print"):
                        if form is not None:
                            button(
                                "Correct",
                                on_click=lambda entry=entry: form.edit(entry),
                                kind="ghost",
                                icon="edit",
                                fit=True,
                                compact=True,
                            )
                        button(
                            "Forget",
                            on_click=lambda entry=entry: confirm_forget(entry.id),
                            kind="forget",
                            icon="delete_outline",
                            fit=True,
                            compact=True,
                        )

    with app_shell(me, active="/visit-prep"):
        # Report times arrive in UTC; the browser shows them in the person's own time zone.
        ui.timer(0.2, lambda: ui.run_javascript(LOCALIZE_TIMES_JS), once=True)
        ui.label(VISIT_PREP_TITLE).classes("ac-title")
        ui.label(VISIT_PREP_LEAD).classes("ac-lead")
        alert("If this might be an emergency, call 911 now.")

        # The four steps at a glance; each one jumps to its card.
        with ui.element("nav").classes("ac-steps ac-no-print").props('aria-label="Steps"'):
            for number, (title, note) in enumerate(VISIT_PREP_STEPS, start=1):
                with ui.link(target=f"#step-{number}").classes("ac-step-link"):
                    ui.label(str(number)).classes("ac-step-number")
                    with ui.column().classes("gap-0"):
                        ui.label(title).classes("ac-step-title")
                        ui.label(note).classes("ac-step-sub")

        for notice in prep.review_notices:
            # Amber, as on the Schedule page: something to check, not an emergency.
            ui.label(notice).classes("ac-note whitespace-pre-wrap")

        with step_card(1, STEP_VISITS_TITLE, STEP_VISITS_NOTE, "step-1"):
            if not prep.paper_visits:
                ui.label("No visit details could be verified in your current papers.")
            for visit in prep.paper_visits:
                # Highlighter yellow, as everywhere in the app: these are the papers' own words.
                with ui.element("div").classes("ac-paper-quote"):
                    ui.label(visit.display_text or visit.text).classes("whitespace-pre-wrap")
                    if visit.clarification:
                        ui.label(visit.clarification).classes("ac-small")
                    with ui.element("span").classes("ac-paper-source"):
                        ui.icon("description").classes("text-base")
                        ui.label(f"From your papers, page {visit.page}")
            for visit in prep.visit_choices:
                choice = visit.choice
                with ui.element("div").classes("ac-plan-box"):
                    ui.label("Your visit plan — your choice, separate from your papers").classes(
                        "font-bold"
                    )
                    ui.label(
                        "Not booked yet"
                        if choice.get("status") == "NOT_BOOKED"
                        else f"Booked: {choice.get('date') or 'date not recorded'} "
                        f"{choice.get('time') or '(time not recorded)'}"
                    )
                    if choice.get("call_on"):
                        ui.label(f"Your reminder to call: {choice['call_on']}")
            button(
                "Add or change a visit plan",
                href="/schedule#plan",
                kind="soft",
                icon="event_note",
                fit=True,
            ).classes("ac-no-print")

        with step_card(2, STEP_HAPPENED_TITLE, STEP_HAPPENED_NOTE, "step-2"):
            happened = report_form(HAPPENED_KINDS, "happened-form")
            report_list(
                "Symptoms",
                prep.symptoms,
                "Nothing saved yet. This does not mean no symptoms occurred.",
                kind="SYMPTOM",
                form=happened,
            )
            report_list(
                "Medicines taken or missed",
                prep.doses,
                "Nothing saved yet. This does not mean every dose was taken.",
                kind="DOSE",
                form=happened,
            )

        with step_card(3, STEP_QUESTIONS_TITLE, STEP_QUESTIONS_NOTE, "step-3"):
            # Filled in once the form below exists; a tap puts the words into its box.
            asking_form: list[ReportForm] = []
            with ui.row().classes("ac-vp-suggestions ac-no-print"):
                for suggestion in SUGGESTED_QUESTIONS:
                    button(
                        suggestion,
                        on_click=lambda words=suggestion: asking_form[0].fill(words),
                        kind="soft",
                        icon="add",
                        fit=True,
                        compact=True,
                    ).classes("ac-vp-suggestion")
            ui.label(SUGGESTED_SOURCE).classes("ac-small ac-no-print")
            asking = report_form({"QUESTION": KINDS["QUESTION"]}, "question-form")
            asking_form.append(asking)
            report_list(
                "Your questions",
                prep.questions,
                "No questions saved yet.",
                kind="QUESTION",
                form=asking,
            )

        with step_card(4, STEP_BRING_TITLE, STEP_BRING_NOTE, "step-4"):
            with ui.row().classes("ac-summary-row"):
                for label, count, kind_name in (
                    ("Visits from your papers", len(prep.paper_visits), None),
                    ("Symptoms", len(prep.symptoms), "SYMPTOM"),
                    ("Medicines taken or missed", len(prep.doses), "DOSE"),
                    ("Questions", len(prep.questions), "QUESTION"),
                ):
                    soft, ink = REPORT_COLORS[kind_name][:2] if kind_name else (TINT, INK_MUTED)
                    with (
                        ui.column()
                        .classes("ac-summary-tile")
                        .style(f"background:{soft};color:{ink}")
                    ):
                        ui.label(str(count)).classes("ac-summary-count")
                        ui.label(label).classes("ac-summary-label")
            small_chip(
                "Your own notes are not checked against your papers and are not medical advice.",
                (TINT, INK_MUTED),
                "person",
                wrap=True,
            )
            button(
                PRINT_PAGE,
                on_click=lambda: ui.run_javascript("window.print()"),
                icon="print",
                fit=True,
            ).classes("ac-no-print")

        old = [entry for entry in history if entry.profile_version_id != prep.profile_version_id]
        if old:
            with ui.column().classes("ac-card w-full gap-3 ac-no-print"):
                report_list(
                    "Earlier paperwork reports — not included in this visit preparation",
                    old,
                    "",
                    kind=None,
                    form=None,
                )
        with ui.row().classes("ac-vp-actions w-full justify-between ac-no-print"):
            button(
                "Forget all reports",
                on_click=lambda: confirm_forget(),
                kind="forget",
                icon="delete_sweep",
                fit=True,
            )
            button("Home", href="/", kind="ghost", icon="home", fit=True)
