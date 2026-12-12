# ruff: noqa: E501  (this file is CSS/SVG text; long lines are normal there)
from nicegui import ui

# A hand-drawn inline picture, so the pages load nothing from outside.
CHECK_SVG = """
<svg viewBox="0 0 80 80" width="96" height="96" role="img" aria-label="Done">
  <circle class="ac-check-circle" cx="40" cy="40" r="30" fill="#E6F0EC" stroke="#1A5D4C" stroke-width="4"/>
  <path class="ac-check-tick" d="M27 41l9 9 18-20" fill="none" stroke="#1A5D4C" stroke-width="5"
        stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""


def success_check() -> ui.html:
    return ui.html(CHECK_SVG, sanitize=False)
