"""Paper quotations and confirmed reports, kept visibly separate. The backend owns all writes."""

import json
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
    LOCALIZE_TIMES_JS,
    REPORT_KIND_PROMPT,
    REPORT_KINDS,
    REVIEW_REPORT,
    WHEN_HINT,
    WHEN_LABEL,
    local_time_html,
)
from ui.layout import show_not_confirmed, show_server_down, signed_in_owner

KINDS = REPORT_KINDS
PATHS = {"SYMPTOM": "symptoms", "DOSE": "doses", "QUESTION": "questions"}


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

    state: dict = {
        "preview": None,
        "entry_id": None,
        "original_local": None,
        "original_time": None,
        "form_revision": 0,
    }
    with app_shell(me, active="/visit-prep"):
        # Report times arrive in UTC; the browser shows them in the person's own time zone.
        ui.timer(0.2, lambda: ui.run_javascript(LOCALIZE_TIMES_JS), once=True)
        ui.label("Prepare for your visit").classes("ac-title")
        ui.label(
            "Bring your papers and these notes to your care team. "
            "Your reports are not verified document facts or medical advice."
        ).classes("ac-lead")
        alert("If this might be an emergency, call 911 now.")
        for notice in prep.review_notices:
            alert(notice)
        with ui.column().classes("ac-card w-full gap-3"):
            ui.label("Visit details from your papers").classes("ac-h2")
            if not prep.paper_visits:
                ui.label("No visit details could be verified in your current papers.")
            for visit in prep.paper_visits:
                ui.label(visit.display_text or visit.text).classes("whitespace-pre-wrap")
                if visit.clarification:
                    ui.label(visit.clarification).classes("ac-small")
                ui.label(f"From your papers, page {visit.page}").classes("ac-small")
            for visit in prep.visit_choices:
                choice = visit.choice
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
            button("Review visit plans", href="/schedule#plan", kind="ghost")

        with ui.column().classes("ac-card w-full gap-3"):
            ui.label("Add or correct a report").classes("ac-h2")
            ui.label(
                "Only save what you personally report. Taken and missed entries do not "
                "change your medicine instructions or reminders."
            )
            ui.label(REPORT_KIND_PROMPT).classes("font-bold")
            # Buttons, not a dropdown: no tester found the dose option inside the dropdown.
            kind = (
                ui.toggle(KINDS, value="SYMPTOM")
                .props("no-caps unelevated")
                .classes("ac-plan-toggle")
            )
            text = ui.textarea("Your own words").props("maxlength=500").classes("w-full")
            dose_hint = ui.label(DOSE_HINT).classes("ac-small")
            medicines = {m.item_id: m.name for m in prep.medicines}
            medicine = ui.select(medicines, label="Medicine from your confirmed list").classes(
                "w-full"
            )
            dose_status = ui.select(
                {"TAKEN": "I took it", "MISSED": "I missed it"},
                value=None,
                label="What I report",
            ).classes("w-full")
            when = ui.input(WHEN_LABEL).props("type=datetime-local").classes("w-full")
            ui.label(WHEN_HINT).classes("ac-small")
            problem = alert("")
            problem.set_visibility(False)

            def invalidate() -> None:
                state["form_revision"] += 1
                state["preview"] = None
                pending.refresh()
                is_dose = kind.value == "DOSE"
                text.set_visibility(not is_dose)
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

            review_button = button(REVIEW_REPORT, on_click=review)
            button(CLEAR_FORM, on_click=start_new, kind="ghost")

            @ui.refreshable
            def pending() -> None:
                preview: EntryPreview | None = state["preview"]
                if preview is None:
                    return
                # Bordered so the check step stands out from the form above it.
                with ui.column().classes("w-full gap-3 rounded-lg border-2 border-current p-4"):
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
            ui.notify(f'Correct the report above, then press "{REVIEW_REPORT}".')
            await ui.run_javascript("window.scrollTo({top:0,behavior:'smooth'})")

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

        def reports(
            title: str, entries: list[MemoryEntry], empty: str, *, current: bool = True
        ) -> None:
            with ui.column().classes("ac-card w-full gap-3"):
                ui.label(title).classes("ac-h2")
                ui.label("Patient-reported — not verified against your papers.").classes("ac-small")
                if not entries:
                    ui.label(empty)
                for entry in entries:
                    with ui.column().classes("w-full gap-1"):
                        ui.label(
                            entry.text
                            or f"{entry.medicine_name}: reported {entry.dose_status.lower()}"
                        )
                        ui.html(local_time_html(entry.occurred_at), sanitize=False).classes(
                            "ac-small"
                        )
                        if entry.safety_tier == 1:
                            alert(
                                "This report triggered emergency guidance when reviewed. "
                                "If symptoms are happening now, call 911."
                            )
                        with ui.row().classes("gap-2"):
                            if current:
                                button(
                                    "Correct report",
                                    on_click=lambda entry=entry: edit(entry),
                                    kind="ghost",
                                )
                            button(
                                "Forget report",
                                on_click=lambda entry=entry: confirm_forget(entry.id),
                                kind="ghost",
                            )

        reports(
            "Symptom timeline",
            prep.symptoms,
            "No symptom reports recorded. This does not mean no symptoms occurred.",
        )
        reports(
            "Taken and missed doses",
            prep.doses,
            "No doses recorded. This does not establish that all doses were taken.",
        )
        reports("Questions for your clinician", prep.questions, "No questions saved yet.")
        old = [entry for entry in history if entry.profile_version_id != prep.profile_version_id]
        if old:
            reports(
                "Earlier paperwork reports — not included in this visit preparation",
                old,
                "",
                current=False,
            )
        button("Forget all reports", on_click=lambda: confirm_forget(), kind="ghost")
        button("Home", href="/", kind="ghost")
