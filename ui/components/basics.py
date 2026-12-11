from collections.abc import Callable

from nicegui import ui

from ui.theme import CHIP_COLORS


def button(
    text: str,
    *,
    kind: str = "primary",
    icon: str | None = None,
    href: str | None = None,
    on_click: Callable | None = None,
    arrow: bool | None = None,
    fit: bool = False,
    compact: bool = False,
) -> ui.button:
    """kind is "primary" (ink), "soft" (white with an outline) or "ghost" (no outline). A button
    with an href is a real link. `fit` sizes it to its words instead of filling the row;
    `compact` makes it a little smaller; `arrow` adds a small arrow after the words."""
    widget = ui.button(text, icon=icon, color=None, on_click=on_click)
    widget.props("unelevated no-caps")
    if href:
        widget.props(f'href="{href}"')
    widget.classes(f"ac-btn ac-btn-{kind}")
    if fit:
        widget.classes("ac-fit")
    if compact:
        widget.classes("ac-compact")
    if arrow:
        widget.classes("has-arrow")
        with widget, ui.element("span").classes("ac-arrow"):
            ui.icon("arrow_forward").classes("text-lg")
    return widget


def chip(label: str, kind: str = "NEUTRAL", icon: str | None = None) -> ui.element:
    """A small colored label. The words always say what the color means."""
    background, text = CHIP_COLORS.get(kind, CHIP_COLORS["NEUTRAL"])
    with (
        ui.element("span")
        .classes(f"ac-chip is-{kind.lower()}")
        .style(f"background:{background};color:{text}") as el
    ):
        if icon:
            ui.icon(icon).classes("text-base")
        ui.label(label)
    return el


def status_note(text: str, kind: str) -> ui.label:
    """A line in the same colors as the chip of that kind, such as a medicine's change note."""
    background, color = CHIP_COLORS.get(kind, CHIP_COLORS["NEUTRAL"])
    return ui.label(text).classes("ac-status-note").style(f"background:{background};color:{color}")


def labelled[E: ui.element](element: E, label: str) -> E:
    """Give an element an accessible name. Set as a property, not parsed from a props string,
    so words from the papers (a quote mark in a name) can never break the markup."""
    element._props["aria-label"] = label
    element.update()
    return element


def alert(text: str) -> ui.label:
    return ui.label(text).classes("ac-alert").props('role="alert"')


def tip(text: str) -> ui.label:
    return ui.label(text).classes("ac-tip")


def icon_bubble(name: str, *, warm: bool = False) -> None:
    with ui.element("div").classes("ac-icon-bubble" + (" warm" if warm else "")):
        ui.icon(name).classes("text-2xl")
