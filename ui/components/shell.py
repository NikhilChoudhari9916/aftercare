from contextlib import contextmanager

from nicegui import ui

from ui.api_client import Me
from ui.backend import BACKEND_URL
from ui.components.basics import button, labelled
from ui.content import sign_out_form

# Ask is a patient's home once the papers are confirmed (ADR-0068). Uploading and reviewing
# papers live in the account menu: they are a once-off, not something done every day.
# The Summary is folded into the Ask home (ADR-0077); its full page stays one click away there.
OWNER_LINKS = [
    ("Ask", "/"),
    ("Schedule", "/schedule"),
    ("Recommendations", "/recommendations"),
    ("Visit prep", "/visit-prep"),
    ("People", "/access"),
]
PAPER_LINKS = [
    ("Your summary", "/summary"),
    ("Upload new papers", "/upload"),
    ("Review your papers", "/confirm"),
]
# Our own drawing (a page with a highlighted line), so nothing is loaded from outside.
LOGO_SVG = (
    '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<path d="M5 3.5h9.5L19 8v12.5H5z" stroke="#191C1B" stroke-width="1.8" '
    'stroke-linejoin="round"/><path d="M14.5 3.5V8H19" stroke="#191C1B" stroke-width="1.8" '
    'stroke-linejoin="round"/><rect x="8" y="12" width="8" height="3" rx="1" fill="#F2D865"/>'
    "</svg>"
)


def _initial(me: Me) -> str:
    name = me.user.display_name.strip()
    return (name[:1] or "?").upper()


def _is_owner(me: Me | None) -> bool:
    return me is not None and any(patient.role == "OWNER" for patient in me.patients)


def _links(me: Me | None) -> list[tuple[str, str]]:
    """The links in the top bar."""
    if me is None:
        return [("How it works", "/#how")]
    if _is_owner(me):
        return list(OWNER_LINKS)
    return [("Home", "/")]  # a person who only helps as an aide starts from their home page


def _menu_links(me: Me) -> list[tuple[str, str]]:
    """The account menu holds every page, including uploading and reviewing papers."""
    return _links(me) + (PAPER_LINKS if _is_owner(me) else [])


def _nav(me: Me | None, active: str) -> None:
    with ui.header(fixed=True, elevated=False).classes("ac-header"):
        with ui.element("nav").classes("ac-nav").props('aria-label="Main"'):
            with ui.link(target="/").classes("ac-logo"):
                ui.html(LOGO_SVG, sanitize=False)
                ui.label("AfterCare").classes("ac-logo-text")
            with ui.element("div").classes("ac-nav-links"):
                for text, target in _links(me):
                    link = ui.link(text, target).classes("ac-nav-link")
                    if target == active:
                        link.classes("is-current").props('aria-current="page"')
            if me is None:
                button("Sign in", href="/#sign-in", fit=True, compact=True)
            else:
                _account_menu(me)


def _account_menu(me: Me) -> None:
    account = ui.button(color=None).props('flat round aria-haspopup="menu"').classes("ac-account")
    with labelled(account, f"Account menu for {me.user.display_name}"):
        ui.label("Menu").classes("ac-menu-word")
        with ui.element("div").classes("ac-avatar"):
            ui.label(_initial(me))
        with ui.menu().props("auto-close").style("min-width:240px"):
            ui.label(me.user.email).classes("ac-menu-email")  # plain text: escaped
            links = _menu_links(me)
            for index, (text, target) in enumerate(links):
                if index == len(_links(me)):
                    ui.separator()
                ui.menu_item(text, on_click=lambda target=target: ui.navigate.to(target))
            ui.separator()
            with ui.element("div").classes("q-pa-xs"):
                ui.html(sign_out_form(BACKEND_URL), sanitize=False).classes("w-full")


@contextmanager
def app_shell(me: Me | None = None, *, bar: bool = False, wide: bool = False, active: str = "/"):
    """The top bar, then a centered page. Everything on screen goes inside this."""
    _nav(me, active)
    classes = "ac-container" + (" has-bar" if bar else "") + (" wide" if wide else "")
    with ui.element("main").classes(classes) as container:
        yield container
        ui.label("Synthetic data only. Not medical advice.").classes("ac-footnote")
