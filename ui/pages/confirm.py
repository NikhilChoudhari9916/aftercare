from typing import Any

from fastapi import Request
from nicegui import ui

from ui.api_client import BackendUnavailable, Draft, DraftItem, Me, NotSignedIn, Rejected
from ui.backend import backend, session_token
from ui.components.art import success_check
from ui.components.basics import alert, button, chip, status_note, tip
from ui.components.decision import KEEP, REMOVE, Decision
from ui.components.shell import app_shell
from ui.content import (
    CARD_GUIDE,
    CARD_GUIDE_TITLE,
    CHANGED_CHIP,
    CONFIRMED_NEXT,
    COURSE_ENDED_CONFIRM,
    DATE_PICKER_LABEL,
    EDIT_FIELDS,
    FIELD_PLACEHOLDERS,
    FIRST_DAY_LABEL,
    FIX_PROBLEM,
    FLAGGED_CHIP,
    GROUP_ICONS,
    GROUP_INTRO,
    HALF_HOURS,
    HOURS_PICKER_LABEL,
    MEDICINE_FIX_TITLE,
    MEDICINE_FIX_WARNING,
    MEDICINE_QUESTION,
    MISSED_INTRO,
    MISSED_TICK,
    MISSED_TITLE,
    NEEDS_FIRST_DAY_CONFIRM,
    NEEDS_LAST_DAY_CONFIRM,
    QUICK_ALL_BUTTON,
    QUICK_REVIEW_LEAD,
    QUICK_TITLE,
    REMOVE_INFO_LABEL,
    REMOVE_NOTE,
    REVIEW_LEAD,
    REVIEW_TITLE,
    SELECT_FIELDS,
    TIER_KEY,
    TIER_WORDS,
    VISIT_CONFIRM_NOTE,
    Step,
    apply_edits,
    build_steps,
    change_line,
    course_last_day,
    field_problem,
    first_day_question,
    group_ok_label,
    hours_text,
    injection_notice,
    item_chip,
    item_headline,
    item_lines,
    keep_label,
    last_day_sentence,
    medicine_facts,
    medicine_name_line,
    medicine_page_line,
    missed_line_label,
    needs_a_look,
    needs_close_look,
    optional_hint,
    quick_kept_note,
    quick_setup_lead,
    quote_note,
    review_counts,
    step_heading,
)
from ui.layout import show_server_down, signed_in_owner


@ui.page("/confirm")
async def confirm_page(request: Request, all: int = 0) -> None:  # noqa: A002  (query name)
    found = await signed_in_owner(request)
    if found is None:
        return
    me, patient = found
    token = session_token(request)

    try:
        draft = await backend.get_draft(token, patient.id)
    except NotSignedIn:
        ui.navigate.to("/")
        return
    except BackendUnavailable:
        show_server_down()
        return
    if draft is None:
        ui.navigate.to("/upload")
        return
    if draft.status == "CONFIRMED":
        show_confirmed(me, draft)
        return
    # Quick setup (ADR-0077) unless the patient asked to review everything one by one.
    show_review(me, draft, patient.id, token, quick=not all)


def show_confirmed(me: Me, draft: Draft) -> None:
    with app_shell(me, active="/confirm"):
        for notice in draft.review_notices:
            with ui.column().classes("ac-card w-full"):
                ui.label("Changes need checking").classes("ac-h2")
                ui.label(notice).classes("whitespace-pre-wrap")
        with ui.column().classes("ac-card ac-hero fade-up"):
            success_check()
            ui.label("Your papers are confirmed").classes("ac-title")
            ui.label(
                f"You confirmed {len(draft.items)} items. "
                "Only confirmed items are ever used to answer your questions."
            ).classes("ac-lead")
        tip(CONFIRMED_NEXT)
        if not draft.review_notices:
            button("Set up your reminders", href="/schedule#plan")
        button("Go to Ask", kind="soft", href="/", icon="forum")
        button("Upload different papers", kind="ghost", href="/upload")
        button("Home", kind="ghost", href="/")


def show_review(
    me: Me, draft: Draft, patient_id: str, token: str | None, quick: bool = False
) -> None:
    """The confirmation screen, one step at a time (ADR-0052). With `quick` (ADR-0077), only
    the items that need a look get a step; the rest, which match the papers word for word and
    have nothing missing, are kept by the final Confirm, which says so."""
    look_ids = {item.id for item in draft.items if needs_a_look(item)}
    auto_ids = {item.id for item in draft.items} - look_ids if quick else set()
    steps = [
        step
        for step in build_steps(draft.items)
        if not quick or any(item_id in look_ids for item_id in step.item_ids)
    ]
    by_id = {item.id: item for item in draft.items}
    decisions: dict[str, str | None] = {
        item.id: KEEP if item.id in auto_ids else None for item in draft.items
    }
    editors: dict[str, dict[str, Any]] = {}
    choices: dict[str, Decision] = {}
    panels: dict[str, ui.element] = {}
    panes: list[ui.element] = []
    position: dict[str, Any] = {"step": 0, "from_review": False}
    # With flagged lines, the patient must say they looked at them before confirming (ADR-0051).
    looked = {"value": not draft.possible_missed_lines}
    last = len(steps)  # the review comes after the last step

    def fixed_ids() -> set[str]:
        return {
            item_id
            for item_id, fields in editors.items()
            if apply_edits(by_id[item_id].data, {k: w.value for k, w in fields.items()}) is not None
        }

    def show(index: int, from_review: bool = False) -> None:
        """Go to a step. `from_review` means the patient came to change one thing: when they
        decide, they go straight back to the review instead of through every step again."""
        position["step"] = index
        position["from_review"] = from_review and index < last
        for number, pane in enumerate(panes):
            pane.set_visibility(number == index)
        intro.set_visibility(index == 0)
        back.set_visibility(index > 0)
        heading.set_text(
            step_heading(index + 1, last, steps[index].label) if index < last else "Review"
        )
        progress.set_value(index / last if last else 1)
        if index == last:
            refresh_review()
        ui.run_javascript("window.scrollTo({top: 0, behavior: 'smooth'})")

    def next_step() -> None:
        show(last if position["from_review"] else position["step"] + 1)

    def go_back() -> None:
        show(last if position["from_review"] else position["step"] - 1)

    def valid(item_ids) -> bool:
        """Kept items' boxes must pass their checks; a removed item is not checked."""
        results = [
            item_is_valid(editors[item_id], panels.get(item_id))
            for item_id in item_ids
            # An item kept by quick setup has no boxes: it is kept exactly as read.
            if decisions[item_id] != REMOVE and item_id in editors
        ]
        if not all(results):
            ui.notify(FIX_PROBLEM, type="warning", position="top")
        return all(results)

    def decide(item_id: str, card: ui.element, value: str | None) -> None:
        """A choice on a single-item step: remember it and move on."""
        if value == KEEP and not valid([item_id]):
            choices[item_id].set_value(None)
            return
        decisions[item_id] = value
        if value == REMOVE:
            card.classes(add="is-removed")
        else:
            card.classes(remove="is-removed")
        if value is not None:
            next_step()

    def group_ok(step: Step) -> None:
        if not valid(step.item_ids):
            return
        for item_id in step.item_ids:
            if decisions[item_id] is None:
                decisions[item_id] = KEEP
        next_step()

    def toggle_remove(item_id: str, row: ui.element, button_widget: ui.button) -> None:
        removed = decisions[item_id] != REMOVE
        decisions[item_id] = REMOVE if removed else None
        if removed:
            row.classes(add="is-removed")
        else:
            row.classes(remove="is-removed")
        button_widget.set_text("Undo remove" if removed else "Remove")

    def tick(value: bool) -> None:
        looked["value"] = value
        confirm.set_enabled(value)

    async def submit() -> None:
        if not valid([item.id for item in draft.items]):
            return
        confirm.set_enabled(False)
        payload: list[dict[str, Any]] = []
        for item in draft.items:
            if decisions[item.id] == REMOVE:
                payload.append({"id": item.id, "action": "remove"})
                continue
            entry: dict[str, Any] = {"id": item.id, "action": "confirm"}
            edits = {key: widget.value for key, widget in editors.get(item.id, {}).items()}
            changed = apply_edits(item.data, edits)
            if changed is not None:
                entry["data"] = changed
            payload.append(entry)
        try:
            await backend.confirm_profile(
                token,
                patient_id,
                draft.version_id,
                payload,
                acknowledged_missed_lines=looked["value"],
            )
        except Rejected as error:
            message.set_text(str(error))
            message.set_visibility(True)
            confirm.set_enabled(looked["value"])
        except NotSignedIn:
            ui.navigate.to("/")
        except BackendUnavailable:
            message.set_text("AfterCare can't reach its server right now. Please try again.")
            message.set_visibility(True)
            confirm.set_enabled(looked["value"])
        else:
            ui.navigate.to("/confirm")

    def refresh_review() -> None:
        kept, fixed, removed = review_counts(decisions, fixed_ids())
        review_body.clear()
        with review_body:
            with ui.row().classes("w-full gap-2 no-wrap"):
                for label, count in (("Looks right", kept), ("Fixed", fixed), ("Removed", removed)):
                    with ui.element("div").classes("ac-fact").style("flex:1"):
                        ui.label(label).classes("ac-fact-label")
                        ui.label(str(count)).classes("ac-fact-value")
            fixed_now = fixed_ids()
            changed_steps = [
                (number, by_id[item_id])
                for number, step in enumerate(steps)
                for item_id in step.item_ids
                if decisions[item_id] == REMOVE or item_id in fixed_now
            ]
            for number, item in changed_steps:
                with ui.row().classes("w-full items-center justify-between no-wrap gap-2"):
                    ui.label(item_headline(item.section, item.data)).classes("font-bold")
                    chip("Removed" if decisions[item.id] == REMOVE else "Fixed", "CHANGED")
                    ui.button("Change", on_click=lambda n=number: show(n, from_review=True)).props(
                        "flat no-caps"
                    )
            if changed_steps:
                ui.label(REMOVE_NOTE).classes("ac-small")

    # ---- the page ----
    with app_shell(me, active="/confirm"):
        with ui.column().classes("w-full gap-2") as intro:
            with ui.column().classes("gap-2 fade-up"):
                ui.label(QUICK_TITLE).classes("ac-title")
                if quick:
                    ui.label(quick_setup_lead(len(draft.items), len(look_ids))).classes("ac-lead")
                    button(QUICK_ALL_BUTTON, kind="ghost", href="/confirm?all=1", fit=True)
                else:
                    ui.label(
                        "AfterCare read your papers. We show you one thing at a time, next to "
                        "the exact words from your papers. Nothing is used until you confirm it."
                    ).classes("ac-lead")
            close_look = needs_close_look([item.quote_status for item in draft.items])
            if close_look:
                alert(close_look)
            notice = injection_notice(draft.injection_flags)
            if notice:
                headline, lines = notice
                alert(headline)
                for line in lines:
                    ui.label(line).classes("ac-small")
            if draft.discharge_date:
                ui.label(f"Discharge date: {draft.discharge_date}").classes("ac-small")
            card_guide()

        with ui.row().classes("w-full items-center justify-between no-wrap"):
            heading = ui.label().classes("ac-kicker").props('role="status"')
            back = ui.button("Back", icon="arrow_back", on_click=go_back)
            back.props("flat no-caps").classes("ac-quiet")
        progress = ui.linear_progress(value=0, show_value=False, size="6px").props(
            'rounded color="primary" track-color="grey-4"'
        )

        for step in steps:
            with ui.column().classes("w-full gap-3") as pane:
                if step.kind == "item":
                    item_card(by_id[step.item_ids[0]], choices, editors, decide, panels)
                else:
                    group_card(
                        step,
                        by_id,
                        editors,
                        decisions,
                        toggle_remove,
                        lambda s=step: group_ok(s),
                        panels,
                    )
            panes.append(pane)

        with ui.column().classes("w-full gap-3") as review:
            with ui.column().classes("ac-card"):
                ui.label(REVIEW_TITLE).classes("ac-title")
                ui.label(QUICK_REVIEW_LEAD if quick else REVIEW_LEAD).classes("ac-lead")
                if auto_ids:
                    ui.label(quick_kept_note(len(auto_ids))).classes("ac-soft")
                review_body = ui.column().classes("w-full gap-2")
                if draft.possible_missed_lines:
                    with ui.column().classes("ac-quote gap-1"):
                        ui.label(MISSED_TITLE).classes("ac-quote-label")
                        ui.label(MISSED_INTRO)
                        for line in draft.possible_missed_lines:
                            ui.label(missed_line_label(line.page, line.excerpt)).classes("ac-small")
                        ui.checkbox(MISSED_TICK, on_change=lambda event: tick(event.value))
                message = alert("")
                message.set_visibility(False)
                confirm = button("Confirm", on_click=submit)
                confirm.set_enabled(looked["value"])
            button("Upload different papers", kind="ghost", href="/upload")
        panes.append(review)
    show(0)


def fact_tiles(data: dict) -> None:
    """The dose and how often, large, because a wrong reading of either one is dangerous."""
    with ui.element("div").classes("ac-facts"):
        for label, value, missing in medicine_facts(data):
            with ui.element("div").classes("ac-fact" + (" is-missing" if missing else "")):
                ui.label(label).classes("ac-fact-label")
                ui.label(value).classes("ac-fact-value")
    if any(missing for _, _, missing in medicine_facts(data)):
        ui.label(
            "Your papers may leave these details out. Do not guess or add a dose or timing. "
            "Check your medicine label or ask your pharmacist or care team."
        ).classes("ac-small")


def item_details(item: DraftItem) -> tuple[ui.element, ui.element | None]:
    """The headline, chips, details and the papers' words.

    Returns the "you changed this" chip and the course notice (if any), which Fix it can hide."""
    data = item.data
    is_medicine = item.section == "medicines"
    flagged = item.quote_status == "not_found"
    with ui.row().classes("w-full items-start justify-between no-wrap gap-3"):
        with ui.column().classes("gap-0 min-w-0"):
            headline = (
                medicine_name_line(data) if is_medicine else item_headline(item.section, data)
            )
            ui.label(headline).classes("font-bold text-xl break-words")
        with ui.column().classes("gap-1 items-end"):
            status = item_chip(item.section, data)
            if status:
                chip(status[0], status[1])
            if flagged:
                chip(FLAGGED_CHIP, "CHANGED", icon="visibility")
            changed_chip = chip(CHANGED_CHIP, "CHANGED", icon="edit")
            changed_chip.set_visibility(False)
    if is_medicine:
        fact_tiles(data)
        if item.instruction_quote:
            ui.label("Complete instructions from your papers:").classes("ac-small")
            ui.label(item.instruction_quote).classes("break-words")
    change = change_line(data.get("change_note")) if is_medicine else None
    for line in item_lines(item.section, data):
        if line == change:  # in the status chip's colors, so the two read as one
            status_note(line, data.get("status") or "NEUTRAL")
        else:
            ui.label(line)
    course_note = None
    if item.course:
        if item.course == "ended":
            course_note = alert(COURSE_ENDED_CONFIRM)
        elif item.course_days:
            course_note = alert(NEEDS_FIRST_DAY_CONFIRM)
        else:
            course_note = alert(NEEDS_LAST_DAY_CONFIRM)
    page = data.get("source_page", "?")
    page_line = medicine_page_line(page) if is_medicine else f"From your papers, page {page}"
    ui.label(page_line).classes("ac-small")
    note = quote_note(item.quote_status)
    if note:
        alert(note)
    return changed_chip, course_note


# Short values that sit two to a row on a wider screen; the rest take the full width.
HALF_WIDTH_FIELDS = {"dose", "frequency", "end_date", "when", "phone", "hours"}


def fix_panel(
    item: DraftItem,
    editors: dict,
    changed_chip: ui.element,
    on_save=None,
    course_note: ui.element | None = None,
    panels: dict | None = None,
) -> None:
    """The "Fix it" fields for one item. `on_save` adds a "Save and next" button.

    `panels` remembers each item's panel, so a box with a problem can be opened and shown."""
    data = item.data
    is_medicine = item.section == "medicines"

    def refresh_changed() -> None:
        edits = {key: widget.value for key, widget in editors[item.id].items()}
        changed_chip.set_visibility(apply_edits(data, edits) is not None)
        if course_note is not None:  # a typed last day settles the notice
            course_note.set_visibility(not (edits.get("end_date") or "").strip())

    editors[item.id] = {}
    title = MEDICINE_FIX_TITLE if is_medicine else "Fix it"
    with ui.expansion(title, icon="edit").classes("ac-fix w-full") as panel:
        if panels is not None:
            panels[item.id] = panel
        if is_medicine:
            with ui.row().classes("ac-fix-note no-wrap items-start gap-2"):
                ui.icon("info_outline").classes("text-lg")
                ui.label(MEDICINE_FIX_WARNING)
        with ui.element("div").classes("ac-fix-grid"):
            select = SELECT_FIELDS.get(item.section)
            if select:
                key, options = select
                label = "Status" if key == "status" else "What to do"
                editors[item.id][key] = (
                    ui.select(options, value=data.get(key), label=label, on_change=refresh_changed)
                    # A plain dropdown everywhere: Quasar otherwise opens a full-screen dialog
                    # on a phone, which looks broken here.
                    .props(
                        'outlined stack-label behavior=menu popup-content-class="ac-select-menu"'
                    )
                    .classes("ac-wide")
                )
            for key, label in EDIT_FIELDS[item.section]:
                field = (
                    ui.input(
                        label,
                        value=data.get(key) or "",
                        on_change=refresh_changed,
                        validation=lambda value, k=key: field_problem(k, value, data.get(k)),
                    )
                    .props(
                        f'outlined stack-label hide-bottom-space '
                        f'placeholder="{FIELD_PLACEHOLDERS.get(key, "")}"'
                    )
                    .classes("" if key in HALF_WIDTH_FIELDS else "ac-wide")
                )
                editors[item.id][key] = field
                if key == "end_date":
                    date_picker(field)
                elif key == "hours":
                    hours_picker(field)
        hint = optional_hint(item.section)
        if hint:
            ui.label(hint).classes("ac-small")
        if on_save:
            button("Save and next", kind="soft", arrow=False, on_click=on_save)


def hours_picker(field: ui.input) -> None:
    """A clock button inside the Hours box: pick when the line opens and closes, and the box
    reads "8:00 AM to 5:00 PM". The patient can still type days or anything else instead."""
    with field:
        with ui.menu().props("no-parent-event") as menu:
            with ui.column().classes("ac-hours-menu gap-3"):
                ui.label(HOURS_PICKER_LABEL).classes("font-bold")
                pick = 'outlined dense behavior=menu popup-content-class="ac-select-menu"'
                opens = ui.select(HALF_HOURS, value="8:00 AM", label="Opens").props(pick)
                closes = ui.select(HALF_HOURS, value="5:00 PM", label="Closes").props(pick)
                opens.classes("w-full")
                closes.classes("w-full")

                def use_hours() -> None:
                    field.set_value(hours_text(opens.value, closes.value))
                    menu.close()

                # The menu is drawn outside the card, so this button carries its own style.
                ui.button("Use these hours", icon="check", on_click=use_hours).props(
                    "unelevated no-caps"
                ).classes("ac-hours-use")
        with field.add_slot("append"):
            ui.button(icon="schedule", on_click=menu.open).props(
                f'flat round dense aria-label="{HOURS_PICKER_LABEL}"'
            ).classes("ac-date-button")


def item_is_valid(fields: dict, panel: ui.element | None) -> bool:
    """Check every box of one item; open its panel when one is wrong, so the red is seen."""
    ok = all(
        [widget.validate() for widget in fields.values() if getattr(widget, "validation", None)]
    )
    if not ok and panel is not None:
        panel.open()
    return ok


def date_picker(field: ui.input) -> None:
    """A calendar button inside a date box. A picked day fills the box as YYYY-MM-DD, the same
    text the patient could type, so nothing about how the date is saved changes."""
    with field:
        with ui.menu().props("no-parent-event") as menu:
            ui.date(on_change=menu.close).bind_value(field).props(
                'mask="YYYY-MM-DD" minimal no-unset color="primary"'
            ).classes("ac-date")
        with field.add_slot("append"):
            ui.button(icon="event", on_click=menu.open).props(
                f'flat round dense aria-label="{DATE_PICKER_LABEL}"'
            ).classes("ac-date-button")


def remove_info_button() -> None:
    """A small (i) that shows what Remove does on hover, so the note takes no room on the card.

    The guide above the steps says the papers do not change, for screens without hover."""
    # Plain CSS shows the note on hover or focus. Quasar's tooltip turns hover off on any
    # screen it thinks is a touch screen, so it showed nothing there.
    label = f"{REMOVE_INFO_LABEL} {REMOVE_NOTE}"
    with ui.element("span").classes("ac-choice-info").props(f'tabindex=0 aria-label="{label}"'):
        ui.icon("info_outline")
        with ui.element("div").classes("ac-info-pop").props('aria-hidden="true"'):
            ui.label(REMOVE_INFO_LABEL).classes("ac-info-pop-title")
            ui.label(REMOVE_NOTE)


def card_guide() -> None:
    """Before the first step: what each card shows and what the buttons do."""
    with ui.column().classes("ac-guide gap-2 fade-up"):
        ui.label(CARD_GUIDE_TITLE).classes("font-bold")
        for icon, text in CARD_GUIDE:
            with ui.row().classes("items-start no-wrap gap-3"):
                ui.icon(icon).classes("ac-guide-icon")
                ui.label(text)


def item_card(item: DraftItem, choices: dict, editors: dict, decide, panels: dict) -> None:
    """One step for one item: its details, "Looks right" or "Remove", and "Fix it"."""
    flagged = item.quote_status == "not_found"
    with ui.column().classes("ac-card fade-up" + (" is-flagged" if flagged else "")) as card:
        changed_chip, course_note = item_details(item)
        if item.section == "follow_ups":
            ui.label(VISIT_CONFIRM_NOTE).classes("ac-small")
        is_medicine = item.section == "medicines"
        if is_medicine:
            with ui.row().classes("w-full items-center justify-between no-wrap"):
                ui.label(MEDICINE_QUESTION).classes("font-bold")
                remove_info_button()
        if is_medicine and item.course == "needs_last_day" and item.course_days:
            _first_day_box(item, editors)
        choices[item.id] = Decision(
            lambda value, i=item.id, c=card: decide(i, c, value),
            keep_label=keep_label(item.section),
        )
        if not is_medicine:
            ui.label(REMOVE_NOTE).classes("ac-small")
        fix_panel(
            item,
            editors,
            changed_chip,
            on_save=lambda i=item.id: choices[i].set_value(KEEP),
            course_note=course_note,
            panels=panels,
        )


def _first_day_box(item: DraftItem, editors: dict) -> None:
    """Ask for the first day at home; code works out the last day and fills it in (ADR-0078)."""
    with ui.column().classes("ac-quote gap-2 w-full"):
        ui.label(first_day_question(item.course_days))
        first = ui.input(FIRST_DAY_LABEL).props(
            'outlined stack-label hide-bottom-space placeholder="YYYY-MM-DD"'
        )
        date_picker(first)
        result = ui.label("").classes("font-bold")

        def changed() -> None:
            last = course_last_day(first.value, item.course_days)
            end_date = editors.get(item.id, {}).get("end_date")
            if last is None or end_date is None:
                result.set_text("")
                return
            end_date.set_value(last.isoformat())  # the last-day box below, which is saved
            result.set_text(last_day_sentence(last))

        first.on_value_change(changed)


def group_card(
    step, by_id: dict, editors: dict, decisions: dict, toggle_remove, on_ok, panels: dict
) -> None:
    """One step for a whole group: every item still shows its words and can be fixed or removed."""
    with ui.column().classes("ac-card fade-up"):
        with ui.row().classes("items-center no-wrap gap-3"):
            ui.icon(GROUP_ICONS.get(step.section, "checklist")).classes("ac-group-icon")
            ui.label(step.label).classes("ac-h2")
            chip(str(len(step.item_ids)), "NEUTRAL")
        with ui.column().classes("ac-fix-note gap-2"):
            with ui.row().classes("no-wrap items-start gap-2"):
                ui.icon("info_outline").classes("text-lg")
                ui.label(GROUP_INTRO.get(step.section, ""))
            if step.section == "warning_signs":
                for tier, meaning in TIER_KEY:
                    with ui.row().classes("items-center no-wrap gap-2 ac-tier-key"):
                        chip(TIER_WORDS[tier], tier)
                        ui.label(meaning)
        for item_id in step.item_ids:
            item = by_id[item_id]
            accent = item.data.get("tier") if step.section == "warning_signs" else None
            with ui.column().classes(f"ac-group-row accent-{(accent or 'none').lower()}") as row:
                changed_chip, _ = item_details(item)
                with ui.row().classes("ac-row-actions items-center gap-2"):
                    remove = ui.button("Remove", icon="close").props("flat no-caps dense")
                    remove.classes("ac-row-remove")
                    remove.on_click(lambda i=item_id, r=row, b=remove: toggle_remove(i, r, b))
                fix_panel(item, editors, changed_chip, panels=panels)
        with ui.row().classes("no-wrap items-start gap-2 ac-papers-note"):
            ui.icon("lock").classes("text-base")
            ui.label(REMOVE_NOTE)
        button(group_ok_label(step.section), on_click=on_ok, arrow=False)
