# ruff: noqa: E501  (this file is CSS text; long lines are normal there)
"""AfterCare's look: one place for colors, type, and the page CSS (ADR-0068).

"Paper": a warm off-white page, white cards with thin borders, ink-black primary buttons, one
green accent, and highlighter yellow for the lines that come from the patient's own papers. Red is
kept for emergencies and amber for "not in your papers" and things to check, so color always means
something. It follows the approved mockup in docs/ui-mockup/. The fonts are served from our own
server: Inter, with the system's monospace for small labels (the mockup's Geist would need a third
party). Every text/background pair below must reach WCAG AA contrast (tests/ui/test_theme.py)."""

from nicegui import ui

# Page and surfaces
PAGE = "#FAF9F6"
SURFACE = "#FFFFFF"
TINT = "#F0EDE6"  # dividers and quiet fills
LINE = "#E7E3DB"
LINE_STRONG = "#D4CFC4"
LABEL_LINE = "#B9B2A3"  # the outline of a "From the drug label" tag; decoration only

# Text
INK = "#191C1B"
INK_SOFT = "#5B615E"
INK_MUTED = "#41463F"

# The one accent
ACCENT = "#1A5D4C"
ACCENT_DARK = "#123F34"
ACCENT_SOFT = "#E6F0EC"

# Meaning colors
DANGER = "#B3261E"
DANGER_DARK = "#8C1D15"
DANGER_SOFT = "#FCEDEB"
NOTE = "#FFF6E0"  # "not in your papers", things to check
NOTE_LINE = "#E8C877"  # its border; decoration only
NOTE_CHIP = "#F6DC94"
NOTE_INK = "#4A3600"
NOTE_TEXT = "#4A3D1A"
CITE = "#F8EBA8"  # highlighter: words from the patient's own papers
CITE_INK = "#3D3208"
HIGHLIGHT = "#F2D865"  # the line an answer used, on the page view
HIGHLIGHT_SOFT = "#FBF3CC"

FONT_STACK = (
    '"Inter", system-ui, -apple-system, "Segoe UI Variable", "Segoe UI", Roboto, '
    '"Helvetica Neue", sans-serif'
)
MONO_STACK = 'ui-monospace, "SF Mono", "Cascadia Mono", Menlo, Consolas, monospace'

# (background, text) for each kind of chip. Words always accompany the color.
CHIP_COLORS = {
    "NEW": (ACCENT_SOFT, ACCENT_DARK),
    "CHANGED": (NOTE_CHIP, NOTE_INK),
    "STOPPED": (DANGER_SOFT, DANGER_DARK),
    "PAUSED": ("#EEEDEA", INK_MUTED),
    "NOT_STATED": (SURFACE, INK_MUTED),
    "CONTINUED": ("#E6EEF5", "#2F4A63"),
    "AS_NEEDED": ("#ECE8FB", "#43358F"),
    "CALL_911": (DANGER, "#FFFFFF"),
    "CALL_CARE_TEAM": (NOTE_CHIP, NOTE_INK),
    "NEUTRAL": (ACCENT_SOFT, ACCENT_DARK),
}

# Visit prep: one color per kind of report the patient adds (soft fill, dark text, and a strong
# color for the chosen button). The kind's icon and words always come with the color.
REPORT_COLORS = {
    "SYMPTOM": ("#ECE8FB", "#43358F", "#5B4BB7"),
    "DOSE": (ACCENT_SOFT, ACCENT_DARK, ACCENT),
    "QUESTION": ("#E6EEF5", "#2F4A63", "#3B6189"),
}
REPORT_ICONS = {"SYMPTOM": "monitor_heart", "DOSE": "medication", "QUESTION": "help_outline"}
# A reported dose: taken in the accent, missed in amber ("something to check").
DOSE_STATUS_COLORS = {"TAKEN": (ACCENT_SOFT, ACCENT_DARK), "MISSED": (NOTE_CHIP, NOTE_INK)}

# Every pair that appears as text on a background, checked by tests/ui/test_theme.py.
TEXT_PAIRS = {
    "body text on the page": (INK, PAGE),
    "secondary text on the page": (INK_SOFT, PAGE),
    "muted text on the page": (INK_MUTED, PAGE),
    "body text on a card": (INK, SURFACE),
    "secondary text on a card": (INK_SOFT, SURFACE),
    "secondary text on a quiet fill": (INK_SOFT, TINT),
    "link on the page": (ACCENT, PAGE),
    "link on a card": (ACCENT, SURFACE),
    "link on a quiet fill": (ACCENT, TINT),
    "primary button": ("#FFFFFF", INK),
    "accent button": ("#FFFFFF", ACCENT),
    "avatar initial": ("#FFFFFF", ACCENT),
    "soft accent fill": (ACCENT_DARK, ACCENT_SOFT),
    "your question bubble": ("#FFFFFF", INK),
    "emergency strip": (DANGER_DARK, DANGER_SOFT),
    "call 911 button": ("#FFFFFF", DANGER),
    "emergency reply": ("#FFFFFF", DANGER),
    "call 911 on the emergency reply": (DANGER_DARK, SURFACE),
    "emergency heading on a card": (DANGER_DARK, SURFACE),
    "alert text": (DANGER_DARK, DANGER_SOFT),
    "not-in-your-papers card": (INK, NOTE),
    "not-in-your-papers hint": (NOTE_TEXT, NOTE),
    "not-in-your-papers chip": (NOTE_INK, NOTE_CHIP),
    "papers tag": (CITE_INK, CITE),
    "drug label tag": (INK_MUTED, SURFACE),
    "used line on the page view": (CITE_INK, CITE),
    "other used line on the page view": (CITE_INK, HIGHLIGHT_SOFT),
    "page text": (INK_MUTED, SURFACE),
    "progress bar count": ("#FFFFFF", INK),
    **{f"{name.lower()} chip": (fg, bg) for name, (bg, fg) in CHIP_COLORS.items()},
    **{
        f"{name.lower()} report on its soft fill": (fg, bg)
        for name, (bg, fg, _) in REPORT_COLORS.items()
    },
    **{
        f"chosen {name.lower()} report button": ("#FFFFFF", strong)
        for name, (_, _, strong) in REPORT_COLORS.items()
    },
    **{
        f"{name.lower()} report icon on a card": (strong, SURFACE)
        for name, (_, _, strong) in REPORT_COLORS.items()
    },
    **{f"{name.lower()} dose chip": (fg, bg) for name, (bg, fg) in DOSE_STATUS_COLORS.items()},
    "papers quote": (CITE_INK, CITE),
    "your plan box": (ACCENT_DARK, ACCENT_SOFT),
    "check your report box": (INK, NOTE),
    "forget button": (DANGER_DARK, SURFACE),
    "visit prep step number": ("#FFFFFF", INK),
    "visit prep step hint": (INK_MUTED, SURFACE),
    "visit prep step hint on hover": (INK_MUTED, TINT),
    "visit prep form label on its fill": (INK, TINT),
    "visits count tile": (INK_MUTED, TINT),
}

ROOT = f"""
:root {{
  --page: {PAGE}; --surface: {SURFACE}; --tint: {TINT}; --line: {LINE}; --line-strong: {LINE_STRONG}; --label-line: {LABEL_LINE};
  --ink: {INK}; --ink-soft: {INK_SOFT}; --ink-muted: {INK_MUTED}; --muted: {INK_SOFT};
  --accent: {ACCENT}; --accent-dark: {ACCENT_DARK}; --accent-soft: {ACCENT_SOFT};
  --danger: {DANGER}; --danger-dark: {DANGER_DARK}; --danger-soft: {DANGER_SOFT};
  --note: {NOTE}; --note-line: {NOTE_LINE}; --note-chip: {NOTE_CHIP}; --note-ink: {NOTE_INK}; --note-text: {NOTE_TEXT};
  --cite: {CITE}; --cite-ink: {CITE_INK}; --highlight: {HIGHLIGHT}; --highlight-soft: {HIGHLIGHT_SOFT};
  --font: {FONT_STACK}; --mono: {MONO_STACK};
  --radius-card: 24px; --radius-rail: 20px; --shadow-lift: 0 16px 40px -28px rgba(25, 28, 27, 0.35);
}}
"""

# Inter, served from our own server (ui/static/fonts, SIL OFL 1.1). Never from a third party.
FONT_URL = "/static/fonts/InterVariable.woff2"
FONT_FACE = f"""
@font-face {{
  font-family: "Inter"; src: url("{FONT_URL}") format("woff2");
  font-weight: 100 900; font-style: normal; font-display: swap;
}}
"""

CSS = (
    FONT_FACE
    + ROOT
    + """
html, body { background: var(--page); }
html, body {
  color: var(--ink); color-scheme: light;
  font-family: var(--font); font-size: 17px; line-height: 1.55; -webkit-font-smoothing: antialiased;
}
h1, h2, h3, p { margin: 0; }
a { color: var(--accent); }
a:hover { color: var(--accent-dark); }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
/* Anything a link jumps to clears the top bar. */
[id], .ac-card, .ac-rail-card { scroll-margin-top: 88px; }

/* Text */
.ac-title { font-size: clamp(2rem, 4.4vw, 2.75rem); line-height: 1.08; font-weight: 600; letter-spacing: -0.03em; color: var(--ink); }
.ac-h2 { font-size: 1.2rem; font-weight: 600; letter-spacing: -0.01em; color: var(--ink); }
.ac-lead { font-size: 1.06rem; color: var(--ink-soft); }
.ac-small { font-size: 0.9rem; color: var(--ink-soft); }
.ac-soft { color: var(--ink-soft); }
.ac-mono { font-family: var(--mono); }
.ac-eyebrow { font-size: 0.78rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-soft); }
.ac-kicker { font-family: var(--mono); font-size: 0.8rem; color: var(--accent); letter-spacing: 0.02em; text-transform: uppercase; }

/* Top bar */
.q-header.ac-header { background: var(--page); color: var(--ink); border-bottom: 1px solid var(--line); box-shadow: none; }
.ac-nav {
  margin: 0 auto; width: 100%; max-width: 1280px; min-height: 64px; padding: 8px 32px; box-sizing: border-box;
  display: flex; align-items: center; gap: 4px 28px;
}
.ac-logo { display: inline-flex; flex-shrink: 0; white-space: nowrap; align-items: center; gap: 10px; min-height: 48px; text-decoration: none; color: var(--ink); }
.ac-logo:hover { color: var(--ink); }
.ac-logo-text { font-size: 1.06rem; font-weight: 600; letter-spacing: -0.01em; }
.ac-nav-links { display: flex; align-items: center; flex: 1 1 auto; flex-wrap: wrap; }
a.ac-nav-link {
  display: inline-flex; align-items: center; min-height: 48px; padding: 0 12px; white-space: nowrap;
  color: var(--ink-soft); font-weight: 500; font-size: 0.95rem; text-decoration: none;
}
a.ac-nav-link:hover { color: var(--ink); }
a.ac-nav-link.is-current { color: var(--ink); font-weight: 600; box-shadow: inset 0 -2px 0 var(--accent); }
.ac-account { margin-left: auto; flex-shrink: 0; min-width: 48px; min-height: 48px; border-radius: 50%; }
.ac-avatar {
  width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center;
  background: var(--accent); color: #FFFFFF; font-weight: 600; font-size: 0.9rem;
}
.ac-menu-word { display: none; }
.ac-menu-email { padding: 10px 16px 8px; font-size: 0.88rem; color: var(--ink-soft); }
.q-menu .q-item { min-height: 48px; }
.q-menu .q-item.ac-menu-out { color: var(--danger-dark); }
@media (max-width: 1060px) {
  .ac-nav-links { display: none; }
  .ac-menu-word { display: inline; margin-right: 8px; text-transform: none; }
}

/* Layout */
.ac-container {
  width: 100%; max-width: 720px; margin: 0 auto; padding: 40px 24px 56px; box-sizing: border-box;
  display: flex; flex-direction: column; gap: 24px; align-items: stretch;
}
.ac-container.wide { max-width: 1280px; padding-left: 32px; padding-right: 32px; }
.ac-container.has-bar { padding-bottom: 140px; }
.ac-footnote { text-align: center; font-size: 0.85rem; color: var(--ink-soft); }

/* Cards. A "glass card" from the old theme is now a plain outlined card. */
.ac-card, .ac-glass-card {
  background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-card);
  padding: 24px; gap: 14px; width: 100%; color: var(--ink); box-sizing: border-box;
}
.ac-card.is-removed { background: var(--tint); }
.ac-card.is-removed > :not(.ac-choice-row) { opacity: 0.55; }
.ac-card.is-flagged { box-shadow: inset 3px 0 0 var(--note-line); }
.ac-hero { align-items: center; text-align: center; padding: 40px 24px; gap: 14px; }
.ac-icon-bubble {
  width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; flex: none;
  background: var(--accent-soft); color: var(--accent-dark);
}
.ac-icon-bubble.warm { background: var(--note); color: var(--note-ink); }
a.ac-action { text-decoration: none; color: inherit; display: block; width: 100%; }
a.ac-action .ac-glass-card { flex-direction: row; align-items: center; gap: 16px; }
a.ac-action:hover .ac-glass-card, a.ac-action:focus-visible .ac-glass-card { border-color: var(--line-strong); }
.ac-step-number { font-family: var(--mono); font-size: 0.85rem; color: var(--accent); }

/* Buttons: set only by class, so they look the same everywhere. Primary is ink, secondary is a white outline. */
.q-btn.ac-btn {
  border-radius: 999px; min-height: 48px; padding: 0 22px; font-size: 1rem; font-weight: 600;
  text-transform: none; width: 100%; letter-spacing: 0; box-shadow: none;
}
.q-btn.ac-btn .q-btn__content { flex-wrap: nowrap; white-space: nowrap; gap: 8px; }
.q-btn.ac-btn.ac-fit { width: auto; align-self: flex-start; }
.q-btn.ac-btn.ac-compact { min-height: 44px; padding: 0 18px; font-size: 0.95rem; }
.ac-arrow { display: inline-grid; place-items: center; flex: none; color: inherit; }
.q-btn.ac-btn-primary { background: var(--ink); color: #FFFFFF; }
.q-btn.ac-btn-primary:hover { background: #000000; }
.q-btn.ac-btn-soft { background: var(--surface); color: var(--ink); border: 1px solid var(--line-strong); }
.q-btn.ac-btn-soft:hover { background: var(--tint); }
.q-btn.ac-btn-ghost { background: transparent; color: var(--ink); }
.q-btn.ac-btn-ghost:hover { background: var(--tint); }
.q-btn.ac-btn.disabled, .q-btn.ac-btn[disabled] { background: var(--line); color: var(--ink-soft); opacity: 1; }
/* Real <button> elements inside plain forms (test sign-in, sign out) */
.ac-nbtn {
  width: 100%; min-height: 48px; border-radius: 999px; font: inherit; font-weight: 600; font-size: 0.98rem;
  cursor: pointer; background: var(--surface); color: var(--ink); border: 1px solid var(--line-strong);
}
.ac-nbtn:hover { background: var(--tint); }
.ac-nbtn.is-link { width: auto; border: 0; background: transparent; color: var(--accent); padding: 0 6px; }
.q-menu .ac-nbtn { border: 0; border-radius: 10px; text-align: left; padding: 0 16px; color: var(--danger-dark); font-weight: 500; }

/* Chips, notes and quotes */
.ac-chip { display: inline-flex; align-items: center; gap: 6px; padding: 2px 10px; border-radius: 999px; font-weight: 600; font-size: 0.8rem; line-height: 1.6; width: fit-content; flex: none; white-space: nowrap; }
.ac-chip.is-not_stated { border: 1px dashed var(--label-line); }
.ac-status-note { width: 100%; padding: 10px 14px; border-radius: 14px; font-weight: 600; }
.ac-alert { background: var(--danger-soft); color: var(--danger-dark); border-radius: 16px; padding: 12px 16px; font-weight: 600; width: 100%; }
.ac-tip { background: var(--accent-soft); color: var(--accent-dark); border-radius: 16px; padding: 12px 16px; width: 100%; }
.ac-note { background: var(--note); color: var(--note-text); border: 1px solid var(--note-line); border-radius: 16px; padding: 14px 18px; width: 100%; }
.ac-quote { background: var(--page); color: var(--ink-muted); border: 1px dashed var(--line-strong); border-radius: 12px; padding: 12px 16px; width: 100%; }
.ac-quote-label { font-family: var(--mono); font-size: 0.75rem; color: var(--ink-soft); }
.ac-facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 14px; width: 100%; }
.ac-fact { min-width: 0; }
.ac-fact-label { font-size: 0.85rem; color: var(--ink-soft); }
.ac-fact-value { font-size: 1.02rem; font-weight: 600; color: var(--ink); overflow-wrap: anywhere; }
.ac-fact.is-missing .ac-fact-value { color: var(--ink-soft); font-weight: 500; }
.ac-papers-note { font-size: 0.85rem; color: var(--ink-soft); line-height: 1.45; }

/* The review screen */
.ac-group-row {
  width: 100%; gap: 8px; padding: 14px 16px 12px 18px; border-radius: 16px;
  border: 1px solid var(--line); background: var(--surface); box-shadow: inset 3px 0 0 var(--accent-soft);
}
.ac-group-row.accent-call_911 { box-shadow: inset 3px 0 0 var(--danger); }
.ac-group-row.accent-call_care_team { box-shadow: inset 3px 0 0 var(--note-line); }
.ac-group-row.is-removed > :not(.ac-row-actions) { opacity: 0.5; }
.ac-group-icon { font-size: 1.4rem; color: var(--accent-dark); background: var(--accent-soft); padding: 10px; border-radius: 12px; flex: none; }
.ac-tier-key { font-size: 0.88rem; flex-wrap: wrap; row-gap: 4px; }
/* Every tap target here is at least 48 px, so it is easy to hit on a phone. */
.q-btn.ac-row-remove {
  min-height: 48px; padding: 0 16px; border-radius: 999px; font-weight: 600; font-size: 0.9rem; text-transform: none;
  background: var(--surface); border: 1px solid var(--line-strong); color: var(--ink) !important;
}
.ac-group-row.is-removed .q-btn.ac-row-remove { background: var(--accent-soft); border-color: transparent; color: var(--accent-dark) !important; }
.ac-row-actions .q-btn { color: var(--ink); }
.ac-group-row .q-expansion-item.ac-fix { border: 0; border-radius: 0; }
.ac-group-row .ac-fix .q-expansion-item__container > .q-item { min-height: 48px; padding: 0 4px; font-size: 0.95rem; font-weight: 600; color: var(--accent); }
.ac-group-row .ac-fix .q-item__section--avatar { min-width: 32px; }
.ac-group-row .ac-fix .nicegui-expansion-content { padding: 6px 0 4px; }
@media (max-width: 520px) {
  .ac-group-row > .nicegui-row:first-child { flex-direction: column-reverse; gap: 6px; }
  .ac-group-row > .nicegui-row:first-child > .nicegui-column:last-child { align-items: flex-start; }
}
.ac-choice-row { gap: 10px; flex-wrap: wrap; width: 100%; }
.ac-plan-toggle .q-btn { min-height: 48px; }
.q-btn.ac-plan-small { min-height: 48px; min-width: 48px; }
.q-btn.ac-choice {
  flex: 0 0 auto; min-width: 0; padding: 0 22px; font-size: 1rem; min-height: 48px; border-radius: 999px;
  font-weight: 600; text-transform: none; background: var(--surface); color: var(--ink); border: 1px solid var(--line-strong);
}
.q-btn.ac-choice .q-icon { font-size: 1.15rem; }
.q-btn.ac-choice .q-btn__content { flex-wrap: nowrap; white-space: nowrap; }
.q-btn.ac-choice-keep { background: var(--ink); color: #FFFFFF; border-color: var(--ink); }
.q-btn.ac-choice-remove { background: var(--surface); color: var(--ink); }
.q-btn.ac-choice.is-keep { background: var(--accent); color: #FFFFFF; border-color: var(--accent); }
.q-btn.ac-choice.is-remove { background: var(--danger); color: #FFFFFF; border-color: var(--danger); }
.ac-choice-info {
  position: relative; flex: 0 0 auto; display: inline-flex; align-items: center; justify-content: center;
  min-width: 48px; min-height: 48px; font-size: 1.4rem; color: var(--accent); cursor: default;
}
.ac-choice-info:hover, .ac-choice-info:focus-visible { color: var(--accent-dark); }
.ac-info-pop {
  display: none; position: absolute; right: 0; top: calc(100% + 4px); z-index: 20; width: 280px;
  max-width: calc(100vw - 48px); padding: 14px 16px; border-radius: 16px; font-size: 0.9rem;
  font-weight: 500; line-height: 1.45; color: var(--ink); background: var(--surface);
  border: 1px solid var(--line); box-shadow: var(--shadow-lift);
}
/* The review screen's date button and reminder-hours menu (48 px targets, #93). */
.q-btn.ac-date-button { color: var(--accent); min-width: 48px; min-height: 48px; }
.ac-date { border-radius: 14px; }
.ac-hours-menu { padding: 14px; width: 240px; }
.q-btn.ac-hours-use {
  width: 100%; min-height: 48px; border-radius: 999px; font-weight: 700;
  background: var(--accent); color: #fff;
}
.ac-info-pop-title { font-weight: 600; margin-bottom: 4px; }
.ac-choice-info:hover .ac-info-pop, .ac-choice-info:focus .ac-info-pop { display: block; }
.q-btn.ac-date-button { min-width: 48px; min-height: 48px; color: var(--accent); }
.ac-date { border-radius: 16px; }
.ac-hours-menu { padding: 16px; width: 260px; }
.q-btn.ac-hours-use { width: 100%; min-height: 48px; border-radius: 999px; font-weight: 600; background: var(--ink); color: #FFFFFF; text-transform: none; }
.ac-guide { width: 100%; padding: 18px 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--line); color: var(--ink); }
.ac-guide-icon { font-size: 1.3rem; color: var(--accent); flex-shrink: 0; margin-top: 1px; }
.q-expansion-item.ac-fix { border-radius: 16px; border: 1px solid var(--line); overflow: hidden; background: var(--surface); }
.ac-fix .q-expansion-item__container > .q-item { min-height: 52px; font-weight: 600; }
.ac-fix .q-expansion-item__container > .q-item .q-icon { color: var(--accent); }
.ac-fix .nicegui-expansion-content { padding: 2px 14px 16px; gap: 14px; }
.ac-fix-note { width: 100%; padding: 12px 14px; border-radius: 12px; font-size: 0.92rem; line-height: 1.45; background: var(--note); color: var(--note-text); }
.ac-fix-grid { display: grid; grid-template-columns: 1fr; gap: 14px; width: 100%; }
@media (min-width: 560px) {
  .ac-fix-grid { grid-template-columns: 1fr 1fr; }
  .ac-fix-grid > .ac-wide { grid-column: 1 / -1; }
}
.ac-fix .q-field--outlined .q-field__control, .ac-field .q-field__control { border-radius: 12px; background: var(--surface); }
.ac-fix .q-field--outlined .q-field__control:before { border-color: var(--line-strong); }
.ac-fix .q-field--outlined.q-field--focused .q-field__control:after { border-color: var(--accent); border-width: 2px; }
.ac-fix .q-field--focused .q-field__label { color: var(--accent); }
.ac-fix .q-field--outlined.q-field--error .q-field__control:before,
.ac-fix .q-field--outlined.q-field--error .q-field__control:after { border-color: var(--danger); }
.ac-fix .q-field--error .q-field__label, .ac-fix .q-field--error .q-field__bottom { color: var(--danger-dark); }
.ac-fix .q-field__label { color: var(--ink-soft); font-weight: 600; }
.q-menu.ac-select-menu { border-radius: 14px; border: 1px solid var(--line); box-shadow: var(--shadow-lift); padding: 4px 0; }
.ac-select-menu .q-item { min-height: 48px; color: var(--ink); }
.ac-select-menu .q-item--active { color: var(--accent-dark); background: var(--accent-soft); font-weight: 600; }

/* Upload box: white with a dashed edge */
.q-uploader.ac-drop {
  width: 100%; max-height: none; border-radius: var(--radius-card); box-shadow: none;
  border: 2px dashed var(--line-strong); background: var(--surface); color: var(--ink);
}
.ac-drop .q-uploader__header { background: transparent; color: var(--ink); padding: 32px 24px; }
.ac-upload-prompt { width: 100%; display: flex; flex-direction: column; align-items: center; gap: 10px; text-align: center; }
.q-btn.ac-upload-browse { min-height: 48px; padding: 0 26px; border-radius: 999px; background: var(--ink); color: #FFFFFF; font-size: 1rem; font-weight: 600; text-transform: none; }
.ac-drop .q-uploader__title { font-size: 1.15rem; font-weight: 600; }
.ac-drop .q-uploader__subtitle { display: none; }
.ac-drop .q-uploader__list { min-height: 0; padding: 0; color: var(--ink); }
.ac-drop .q-uploader__file { color: var(--ink); }

/* Progress steps while a document is read */
.ac-step { display: flex; align-items: center; gap: 14px; }
.ac-step-dot { width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; flex: none; border: 2px solid var(--line-strong); color: var(--ink-soft); background: var(--surface); }
.ac-step.is-done .ac-step-dot { background: var(--accent); border-color: var(--accent); color: #FFFFFF; }
.ac-step.is-active .ac-step-dot { background: var(--accent-soft); border-color: var(--accent); color: var(--accent-dark); }
.ac-step.is-active .ac-step-text { font-weight: 600; }
.ac-step.is-pending .ac-step-text { color: var(--ink-soft); }

/* The floating progress bar on the review screen: an ink pill */
.q-footer.ac-bar { background: transparent; border: 0; box-shadow: none; pointer-events: none; }
.ac-bar-inner {
  pointer-events: auto; width: min(680px, calc(100% - 32px)); margin: 0 auto 16px; padding: 10px 10px 10px 24px; gap: 14px;
  display: flex; align-items: center; background: var(--ink); color: #FFFFFF; border-radius: 999px;
  box-shadow: 0 20px 40px -20px rgba(25, 28, 27, 0.6); box-sizing: border-box;
}
.ac-bar-inner .ac-small, .ac-bar-inner .ac-bar-count { color: #FFFFFF; }
.ac-bar .q-circular-progress { flex: none; color: var(--highlight) !important; }
.ac-bar-count { white-space: nowrap; font-weight: 600; font-size: 0.95rem; }
.ac-bar .q-btn.ac-btn { min-width: 0; }
.ac-bar .q-btn.ac-btn-primary { background: #FFFFFF; color: var(--ink); }
.ac-bar .q-btn.ac-btn-primary:hover { background: var(--tint); }
.ac-bar .q-btn.ac-btn.disabled, .ac-bar .q-btn.ac-btn[disabled] { background: #41463F; color: #D4CFC4; }

/* The Ask workspace: the conversation, and a rail beside it (Today, or the page an answer used) */
.ac-workspace { display: flex; flex-wrap: wrap; gap: 32px; align-items: flex-start; width: 100%; }
.ac-chat { flex: 999 1 560px; min-width: 0; display: flex; flex-direction: column; gap: 20px; }
.ac-side { flex: 1 1 300px; max-width: 380px; min-width: 0; display: flex; flex-direction: column; gap: 12px; position: sticky; top: 84px; max-height: calc(100vh - 100px); overflow-y: auto; overscroll-behavior: contain; padding-bottom: 8px; }
.ac-side.is-page { max-width: 440px; }
.ac-emergency-strip {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 16px;
  padding: 8px 8px 8px 18px; border-radius: 999px; background: var(--danger-soft); color: var(--danger-dark);
  position: sticky; top: 76px; z-index: 5;
  /* A band of page color around the pinned strip hides whatever scrolls behind it. */
  box-shadow: 0 0 0 12px var(--page);
}
.ac-emergency-strip .ac-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--danger); flex: none; }
.ac-emergency-text { display: inline-flex; align-items: center; gap: 10px; font-weight: 600; font-size: 1rem; }
a.ac-call-911 {
  display: inline-flex; align-items: center; min-height: 48px; padding: 0 20px; border-radius: 999px;
  background: var(--danger); color: #FFFFFF; font-weight: 600; font-size: 0.95rem; text-decoration: none;
}
a.ac-call-911:hover { color: #FFFFFF; background: var(--danger-dark); }
.ac-welcome { display: flex; flex-direction: column; gap: 32px; max-width: 680px; width: 100%; margin: 0 auto; padding: 32px 0 8px; }
.ac-hello { font-size: clamp(2rem, 4.6vw, 2.75rem); line-height: 1.08; font-weight: 600; letter-spacing: -0.03em; }
.ac-doc-chip {
  display: inline-flex; align-self: flex-start; align-items: center; gap: 10px; padding: 6px 14px 6px 10px;
  border-radius: 999px; background: var(--surface); border: 1px solid var(--line); font-size: 0.85rem; color: var(--ink-soft);
}
.ac-suggestions { display: flex; flex-direction: column; border-top: 1px solid var(--line); }
.q-btn.ac-suggestion {
  width: 100%; min-height: 56px; padding: 0 4px; border-radius: 0; border-bottom: 1px solid var(--line);
  color: var(--ink); background: transparent; font-size: 1.02rem; font-weight: 500; text-transform: none; text-align: left;
}
.q-btn.ac-suggestion .q-btn__content { justify-content: space-between; flex-wrap: nowrap; gap: 12px; }
.q-btn.ac-suggestion .q-icon { color: var(--accent); font-size: 1.15rem; }
.q-btn.ac-suggestion:hover { background: var(--tint); }
.ac-thread { display: flex; flex-direction: column; gap: 20px; }
.ac-q {
  align-self: flex-end; max-width: 76%; padding: 12px 18px; border-radius: 20px 20px 6px 20px;
  background: var(--ink); color: #FFFFFF; font-size: 1.02rem; overflow-wrap: anywhere; white-space: pre-wrap;
}
.ac-reply {
  display: flex; flex-direction: column; gap: 14px; padding: 24px; border-radius: var(--radius-card);
  background: var(--surface); border: 1px solid var(--line); width: 100%; box-sizing: border-box;
}
.ac-reply.is-gap { background: var(--note); border-color: var(--note-line); }
.ac-reply.is-gap .ac-reply-hint { color: var(--note-text); }
.ac-reply.is-emergency { background: var(--danger); border-color: var(--danger); color: #FFFFFF; }
.ac-reply.is-emergency .ac-answer { color: #FFFFFF; font-size: 1.12rem; font-weight: 600; line-height: 1.45; }
a.ac-reply-911 {
  display: inline-flex; align-items: center; justify-content: center; min-height: 56px; border-radius: 999px;
  background: #FFFFFF; color: var(--danger-dark); font-weight: 700; font-size: 1.1rem; text-decoration: none;
}
a.ac-reply-911:hover { color: var(--danger-dark); background: var(--tint); }
a.ac-call-team {
  align-self: flex-start; display: inline-flex; align-items: center; gap: 10px; min-height: 48px; padding: 0 18px 0 8px;
  border-radius: 999px; background: var(--accent-soft); color: var(--accent-dark); font-weight: 600; text-decoration: none;
}
a.ac-call-team .ac-call-icon { width: 34px; height: 34px; border-radius: 50%; background: var(--accent); color: #FFFFFF; display: inline-grid; place-items: center; }
.ac-answer { font-size: 1.04rem; color: var(--ink); line-height: 1.6; }
.ac-answer p { margin: 0 0 12px; }
.ac-answer > :last-child { margin-bottom: 0; }
.ac-answer-list { margin: 0 0 12px; padding: 0 0 0 20px; display: flex; flex-direction: column; gap: 8px; }
.ac-diet-box { background: var(--accent-soft); border: 1px solid var(--accent); border-left-width: 5px; border-radius: 16px; padding: 18px 22px; }
.ac-diet-box .ac-diet-lead { font-weight: 600; margin: 0 0 10px; }
.ac-diet-list { margin: 0 0 12px; padding: 0 0 0 22px; display: flex; flex-direction: column; gap: 6px; }
.ac-diet-list li::marker { color: var(--accent); }
.ac-diet-mark { font-size: 0.7rem; color: var(--accent-dark); font-weight: 700; margin-left: 3px; }
.ac-diet-notes p { margin: 0 0 8px; font-size: 0.9rem; color: var(--ink-soft); }
.ac-diet-sources { border-top: 1px solid var(--accent); margin-top: 12px; padding-top: 10px; font-size: 0.8rem; color: var(--ink-soft); }
.ac-diet-sources p { margin: 0 0 4px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; }
.ac-diet-sources ol { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; }
.ac-diet-num { display: inline-block; min-width: 18px; font-weight: 700; color: var(--accent-dark); }
.ac-diet-sources a { color: var(--accent-dark); text-decoration: underline; }
.ac-answer .ac-answer-note { background: var(--note); color: var(--note-text); border: 1px solid var(--note-line); border-radius: 14px; padding: 12px 16px; font-size: 0.95rem; }
.ac-cite, .ac-cite-label {
  display: inline-flex; align-items: center; padding: 0 8px; margin: 0 2px; border-radius: 6px;
  font-size: 0.82rem; font-weight: 600; line-height: 1.65; white-space: nowrap; vertical-align: baseline;
}
.ac-cite { background: var(--cite); color: var(--cite-ink); cursor: pointer; }
.ac-cite:hover { box-shadow: 0 0 0 2px var(--ink); }
.ac-cite-label { background: var(--surface); color: var(--ink-muted); border: 1px solid var(--label-line); }
.ac-reply-tools { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; border-top: 1px solid var(--tint); padding-top: 8px; }
.ac-follows { display: flex; flex-wrap: wrap; gap: 8px; }
.q-btn.ac-follow {
  min-height: 48px; padding: 0 16px; border-radius: 999px; border: 1px solid var(--line-strong);
  background: var(--surface); color: var(--ink); font-size: 0.95rem; font-weight: 500; text-transform: none;
}
.q-btn.ac-follow .q-btn__content { white-space: normal; text-align: left; }
.q-btn.ac-follow:hover { background: var(--tint); }
.q-btn.ac-quiet { min-height: 48px; padding: 0 12px; border-radius: 999px; color: var(--ink); background: transparent; font-weight: 600; font-size: 0.95rem; text-transform: none; }
.q-btn.ac-quiet:hover { background: var(--tint); }
.q-btn.ac-source-link {
  min-height: 48px; padding: 0 6px; border-radius: 10px; color: var(--ink); background: transparent;
  font-weight: 600; font-size: 0.95rem; text-transform: none; justify-content: flex-start;
}
.q-btn.ac-source-link .q-icon { font-size: 1.1rem; }
.ac-sources { display: flex; flex-direction: column; border-top: 1px solid var(--tint); padding-top: 4px; }
.ac-waiting {
  display: inline-flex; align-self: flex-start; align-items: center; gap: 12px; padding: 12px 18px; border-radius: 999px;
  background: var(--surface); border: 1px solid var(--line); color: var(--ink-soft);
}
.ac-waiting-dots { display: inline-flex; gap: 4px; }
.ac-waiting-dots span { width: 6px; height: 6px; border-radius: 50%; background: var(--accent); animation: ac-blink 1.2s infinite ease-in-out both; }
.ac-waiting-dots span:nth-child(2) { animation-delay: 0.15s; }
.ac-waiting-dots span:nth-child(3) { animation-delay: 0.3s; }
.ac-composer-wrap { display: flex; flex-direction: column; gap: 10px; max-width: 760px; width: 100%; margin: 0 auto; position: sticky; bottom: 0; z-index: 4; padding: 12px 0 16px; background: var(--page); }
.ac-composer {
  display: flex; align-items: flex-end; gap: 12px; padding: 12px 12px 12px 22px; border-radius: 28px;
  background: var(--surface); border: 1px solid var(--line-strong); box-shadow: var(--shadow-lift);
}
.ac-composer:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft), var(--shadow-lift); }
.ac-composer textarea {
  flex: 1; min-width: 0; min-height: 48px; max-height: 200px; resize: none; border: 0; outline: none; background: transparent;
  color: var(--ink); caret-color: var(--ink); font: inherit; font-size: 1.06rem; line-height: 1.5; padding: 10px 0;
}
.ac-composer textarea::placeholder { color: #6E746F; }
.ac-composer-side { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; }
.ac-count { font-family: var(--mono); font-size: 0.72rem; color: var(--ink-soft); }
.q-btn.ac-send { width: 48px; height: 48px; min-height: 48px; border-radius: 50%; background: var(--ink); color: #FFFFFF; flex: none; }
.q-btn.ac-send:hover { background: #000000; }
.ac-disclaimer { margin: 0; text-align: center; font-size: 0.85rem; color: var(--ink-soft); }
.ac-new-papers { display: flex; flex-direction: column; gap: 12px; padding: 18px 20px; border-radius: 20px; background: var(--note); border: 1px solid var(--note-line); color: var(--ink); }
.ac-schedule-mini { display: flex; flex-direction: column; gap: 6px; padding: 14px 16px; border-radius: 16px; background: var(--page); border: 1px solid var(--line); }

/* The Today rail */
.ac-rail-card {
  display: flex; flex-direction: column; gap: 12px; padding: 20px; background: var(--surface);
  border: 1px solid var(--line); border-radius: var(--radius-rail); width: 100%; box-sizing: border-box;
}
.ac-rail-card.is-row { flex-direction: row; gap: 14px; }
.ac-rail-title { margin: 0; font-size: 0.78rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-soft); }
.ac-rail-title.is-sos { color: var(--danger-dark); display: flex; align-items: center; gap: 8px; }
.ac-rail-head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
.ac-rail-head h2 { margin: 0; font-size: 1.1rem; font-weight: 600; }
.ac-timeline { display: flex; flex-direction: column; gap: 6px; }
.ac-timeline-track { position: relative; height: 24px; }
.ac-timeline-line { position: absolute; left: 0; right: 0; top: 11px; height: 2px; border-radius: 2px; background: var(--line); }
.ac-timeline-done { position: absolute; left: 0; top: 11px; height: 2px; border-radius: 2px; background: var(--accent); }
.ac-timeline-dot { position: absolute; top: 5px; width: 14px; height: 14px; margin-left: -7px; border-radius: 50%; box-sizing: border-box; border: 2px solid var(--accent); background: var(--surface); }
.ac-timeline-dot.is-done { background: var(--accent); }
.ac-timeline-now { position: absolute; top: 0; width: 2px; height: 24px; margin-left: -1px; background: var(--ink); }
.ac-timeline-labels { position: relative; height: 16px; font-family: var(--mono); font-size: 0.7rem; color: var(--ink-soft); }
.ac-timeline-labels > * { position: absolute; top: 0; white-space: nowrap; }
.ac-dose-slot { display: flex; flex-direction: column; gap: 2px; }
.ac-dose-slot-title { margin: 0; font-family: var(--mono); font-size: 0.76rem; font-weight: 500; color: var(--ink-soft); }
.ac-dose-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 4px 0; min-height: 56px; }
.ac-dose-row + .ac-dose-row { border-top: 1px solid var(--tint); }
.ac-dose-name { font-weight: 600; overflow-wrap: anywhere; line-height: 1.3; }
.ac-dose-row.is-taken .ac-dose-name { color: var(--ink-soft); text-decoration: line-through; text-decoration-color: var(--label-line); }
.ac-dose-when { font-size: 0.85rem; font-weight: 600; color: var(--accent); }
.ac-dose-when.is-missed { color: var(--note-ink); }
.q-btn.ac-take { min-height: 48px; padding: 0 16px; border-radius: 999px; background: var(--accent); color: #FFFFFF; font-weight: 600; font-size: 0.9rem; text-transform: none; flex: none; }
.q-btn.ac-take.is-line { background: var(--surface); color: var(--ink); border: 1px solid var(--line-strong); }
.ac-dose-confirm { display: flex; flex-direction: column; gap: 8px; padding: 12px 14px; border-radius: 14px; background: var(--accent-soft); color: var(--accent-dark); }
.ac-date-tile {
  flex: none; width: 52px; height: 56px; border-radius: 12px; background: var(--accent-soft); color: var(--accent-dark);
  display: flex; flex-direction: column; align-items: center; justify-content: center; line-height: 1.1;
}
.ac-date-tile.is-unknown { background: #EEEDEA; color: var(--ink-muted); }
.ac-date-tile-month { font-family: var(--mono); font-size: 0.7rem; }
.ac-date-tile-day { font-size: 1.3rem; font-weight: 600; }
.ac-sos-list { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 6px; font-size: 0.95rem; }
.ac-sos-list li { display: flex; gap: 10px; align-items: flex-start; }
.ac-sos-list .q-icon { color: var(--danger); margin-top: 2px; flex: none; }
a.ac-phone { display: inline-flex; align-items: center; min-height: 44px; font-family: var(--mono); font-weight: 500; color: var(--accent); }
a.ac-call-round { flex: none; width: 48px; height: 48px; border-radius: 50%; background: var(--accent-soft); color: var(--accent-dark); display: inline-grid; place-items: center; text-decoration: none; }
a.ac-rail-link { display: inline-flex; align-items: center; min-height: 48px; color: var(--accent); font-weight: 600; font-size: 0.95rem; text-decoration: none; }
a.ac-rail-link:hover { text-decoration: underline; }

/* The page an answer used, beside the conversation */
.ac-page-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.q-btn.ac-page-nav { width: 48px; height: 48px; min-height: 48px; border-radius: 50%; border: 1px solid var(--line); background: var(--surface); color: var(--ink); }
.ac-page-figure {
  margin: 0; padding: 28px 26px 32px; background: var(--surface); border: 1px solid var(--line); border-radius: 6px;
  box-shadow: 0 24px 48px -32px rgba(25, 28, 27, 0.3); display: flex; flex-direction: column; gap: 12px;
  font-size: 0.9rem; line-height: 1.6; color: var(--ink-muted);
}
.ac-page-caption { font-family: var(--mono); font-size: 0.72rem; color: var(--ink-soft); }
.ac-page-line { margin: 0; padding: 8px 10px; border-radius: 4px; background: var(--highlight-soft); color: var(--cite-ink); white-space: pre-wrap; overflow-wrap: anywhere; }
.ac-page-line.is-selected { background: var(--cite); box-shadow: inset 3px 0 0 var(--ink); }

/* Setup, before the papers are confirmed */
.ac-setup-bar { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
.ac-setup-bar span { height: 6px; border-radius: 999px; background: var(--line); }
.ac-setup-bar span.is-done { background: var(--accent); }
.ac-setup-bar span.is-now { background: var(--accent); opacity: 0.45; }
.ac-setup-list { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; border-top: 1px solid var(--line); }
.ac-setup-row { display: flex; align-items: center; gap: 20px; padding: 20px 4px; border-bottom: 1px solid var(--line); color: var(--ink-soft); }
.ac-setup-row .ac-setup-name { flex: 1; font-size: 1.1rem; font-weight: 500; }
.ac-setup-now {
  display: flex; flex-direction: column; gap: 18px; padding: 28px 28px 32px; margin: 12px 0; background: var(--surface);
  border: 1px solid var(--line); border-radius: var(--radius-card); box-shadow: 0 24px 48px -36px rgba(25, 28, 27, 0.4);
}
.ac-setup-now .ac-setup-name { flex: 1; font-size: 1.5rem; font-weight: 600; letter-spacing: -0.015em; color: var(--ink); }
.ac-setup-indent { margin-left: 48px; }
@media (max-width: 560px) { .ac-setup-indent { margin-left: 0; } }

/* Signed-out home */
.ac-landing { display: flex; flex-direction: column; gap: 88px; padding-top: 24px; }
.ac-landing-hero { display: flex; flex-wrap: wrap; gap: 56px; align-items: center; }
.ac-landing-copy { flex: 1 1 460px; min-width: 0; display: flex; flex-direction: column; gap: 26px; }
.ac-landing-title { font-size: clamp(2.6rem, 6vw, 4rem); line-height: 1.02; font-weight: 600; letter-spacing: -0.035em; }
.ac-landing-art { flex: 1 1 460px; min-width: 0; position: relative; height: 460px; }
.ac-art-page {
  position: absolute; left: 0; top: 0; width: 64%; height: 420px; box-sizing: border-box; padding: 30px 26px; background: var(--surface);
  border: 1px solid var(--line); border-radius: 6px; box-shadow: 0 24px 48px -28px rgba(25, 28, 27, 0.25); display: flex; flex-direction: column; gap: 12px;
}
.ac-art-bar { height: 8px; border-radius: 3px; background: var(--line); }
.ac-art-answer {
  position: absolute; right: 0; top: 96px; width: 46%; box-sizing: border-box; padding: 20px; background: var(--surface);
  border: 1px solid var(--line); border-radius: 20px; box-shadow: 0 24px 48px -24px rgba(25, 28, 27, 0.3); display: flex; flex-direction: column; gap: 12px;
}
.ac-art-q { align-self: flex-end; padding: 8px 14px; border-radius: 16px 16px 4px 16px; background: var(--ink); color: #FFFFFF; font-size: 0.9rem; }
.ac-how { margin: 0; padding: 0; list-style: none; display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); border-top: 1px solid var(--ink); }
.ac-how li { display: flex; flex-direction: column; gap: 10px; padding: 24px 32px 0 0; }
.ac-how h2 { font-size: 1.4rem; line-height: 1.2; font-weight: 600; letter-spacing: -0.015em; }
.ac-test-people { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 8px; max-width: 520px; }
.ac-test-people .ac-nbtn { padding: 0 18px; border-style: dashed; white-space: nowrap; }
.ac-landing-foot { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 16px; padding: 22px 26px; border-radius: 20px; background: var(--surface); border: 1px solid var(--line); }

/* The schedule's week: one calm card per day, the patient's own times inside */
.ac-week { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 12px; align-items: start; }
.ac-week-day { display: flex; flex-direction: column; gap: 10px; padding: 16px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-rail); min-width: 0; }
.ac-week-day.is-today { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
.ac-week-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.ac-week-name { font-weight: 600; }
.ac-week-date { font-size: 0.85rem; color: var(--ink-soft); }
.ac-week-slot { display: flex; flex-direction: column; gap: 2px; padding: 8px 10px; border-radius: 12px; background: var(--accent-soft); color: var(--accent-dark); line-height: 1.35; }
.ac-week-time { font-family: var(--mono); font-size: 0.74rem; opacity: 0.85; white-space: nowrap; }
.ac-week-visit { padding: 8px 10px; border-radius: 12px; background: var(--note); color: var(--note-ink); font-size: 0.9rem; }
.ac-week-empty { font-size: 0.85rem; color: var(--ink-muted); }

/* The schedule's day strip */
.ac-day-strip { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; align-items: start; }
.ac-day-col { display: flex; flex-direction: column; gap: 10px; padding: 20px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-rail); min-width: 0; }
.ac-day-time { font-family: var(--mono); font-size: 0.85rem; color: var(--ink-soft); }
.ac-day-med { display: flex; flex-direction: column; padding: 12px 14px; border-radius: 12px; background: var(--accent-soft); color: var(--accent-dark); line-height: 1.35; }
.ac-list-rows { display: flex; flex-direction: column; border-top: 1px solid var(--line); }
.ac-list-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 60px; padding: 10px 4px; border-bottom: 1px solid var(--line); }
.ac-dashed { padding: 24px; border-radius: 20px; border: 1px dashed var(--line-strong); }

/* Success mark that draws itself */
.ac-check-circle { stroke-dasharray: 190; stroke-dashoffset: 190; animation: ac-draw 0.7s ease forwards; }
.ac-check-tick { stroke-dasharray: 60; stroke-dashoffset: 60; animation: ac-draw 0.45s ease 0.55s forwards; }

/* Motion: short and quiet */
.fade-up { animation: ac-fade-up 0.25s ease both; }
.ac-spin { animation: ac-spin 1s linear infinite; }
@keyframes ac-fade-up { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
@keyframes ac-draw { to { stroke-dashoffset: 0; } }
@keyframes ac-spin { to { transform: rotate(360deg); } }
@keyframes ac-blink { 0%, 80%, 100% { opacity: 0.25; } 40% { opacity: 1; } }
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
  .ac-check-circle, .ac-check-tick { stroke-dashoffset: 0; }
}
"""
)


# Visit prep. The three report buttons each wear their kind's color and icon (Material Icons is
# served by NiceGUI itself); the chosen one is filled. Quasar fills it with its "primary" color, so
# each button sets that color to its own kind's. Order follows ui.content.REPORT_KINDS.
VISIT_PREP_CSS = """
.ac-vp-head { display: flex; align-items: center; gap: 12px; width: 100%; }
.ac-vp-head .ac-h2 { flex: 1 1 auto; }
.ac-vp-icon { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; flex: none; }
.ac-vp-icon .q-icon { font-size: 1.4rem; }
.ac-paper-quote {
  background: var(--cite); color: var(--cite-ink); border-left: 4px solid var(--highlight);
  border-radius: 12px; padding: 12px 16px; width: 100%; box-sizing: border-box; display: flex; flex-direction: column; gap: 6px;
}
.ac-paper-quote .ac-paper-source { font-size: 0.85rem; font-weight: 600; color: var(--cite-ink); display: inline-flex; align-items: center; gap: 6px; }
.ac-plan-box { background: var(--accent-soft); color: var(--accent-dark); border-radius: 12px; padding: 12px 16px; width: 100%; box-sizing: border-box; display: flex; flex-direction: column; gap: 4px; }
.ac-kind-toggle { display: flex; flex-wrap: wrap; gap: 10px; box-shadow: none; border-radius: 0; background: transparent; }
.ac-kind-toggle .q-btn {
  flex: 1 1 180px; min-height: 56px; border-radius: 16px !important; border: 1px solid var(--line-strong);
  background: var(--surface); color: var(--ink); font-weight: 600; font-size: 0.98rem; text-transform: none;
}
.ac-kind-toggle .q-btn .q-btn__content { gap: 8px; flex-wrap: nowrap; }
.ac-kind-toggle .q-btn .q-btn__content::before { font-family: "Material Icons"; font-size: 1.35rem; font-weight: normal; line-height: 1; }
.ac-kind-toggle .q-btn[aria-pressed="true"] { color: #FFFFFF; border-color: transparent; }
.ac-kind-toggle .q-btn.disabled { opacity: 0.6 !important; }
.ac-report-card { border-left-width: 6px; border-left-style: solid; }
.ac-report-entry { border-top: 1px solid var(--line); padding-top: 12px; width: 100%; gap: 6px; }
.ac-report-entry:first-of-type { border-top: 0; padding-top: 0; }
.ac-report-time { font-size: 0.85rem; color: var(--ink-soft); display: inline-flex; align-items: center; gap: 6px; }
.ac-report-text { font-size: 1rem; color: var(--ink); white-space: pre-wrap; }
.ac-check-box { background: var(--note); color: var(--ink); border: 1px solid var(--note-line); border-radius: 16px; padding: 16px; width: 100%; box-sizing: border-box; }
.q-btn.ac-btn.ac-btn-forget { background: transparent; color: var(--danger-dark); }
.q-btn.ac-btn.ac-btn-forget:hover { background: var(--danger-soft); }
.ac-vp-actions { gap: 4px; flex-wrap: wrap; }
.ac-chip.is-wrap { white-space: normal; flex: 0 1 auto; }
.ac-steps { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; width: 100%; }
@media (max-width: 760px) { .ac-steps { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.ac-step-link {
  display: flex; align-items: flex-start; gap: 10px; padding: 12px; border-radius: 14px;
  background: var(--surface); border: 1px solid var(--line); color: var(--ink); text-decoration: none;
}
.ac-step-link:hover, .ac-step-link:focus-visible { border-color: var(--line-strong); background: var(--tint); }
.ac-step-number {
  width: 32px; height: 32px; border-radius: 50%; background: var(--ink); color: #FFFFFF;
  display: grid; place-items: center; font-weight: 700; flex: none;
}
.ac-step-title { font-weight: 700; font-size: 0.95rem; line-height: 1.25; }
.ac-step-sub { font-size: 0.8rem; color: var(--ink-muted); line-height: 1.2; }
.ac-step-card { scroll-margin-top: 80px; }
.ac-step-head { display: flex; align-items: center; gap: 12px; }
.ac-step-head .ac-step-number { width: 36px; height: 36px; font-size: 1.05rem; }
.ac-step-note { color: var(--ink-muted); }
.ac-form-box { background: var(--tint); border-radius: 16px; padding: 16px; box-sizing: border-box; scroll-margin-top: 80px; }
.ac-form-box .q-field--outlined .q-field__control { background: var(--surface); }
.ac-report-list { border-left: 4px solid var(--line-strong); padding-left: 14px; box-sizing: border-box; }
.ac-vp-suggestions { display: flex; flex-wrap: wrap; gap: 8px; width: 100%; }
.ac-step-card .q-btn { max-width: 100%; }
.ac-step-card .q-btn .q-btn__content { flex-wrap: nowrap; }
.ac-step-card .q-btn .block { white-space: normal; text-align: left; }
.ac-summary-row { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; width: 100%; }
@media (max-width: 760px) { .ac-summary-row { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.ac-summary-tile { border-radius: 14px; padding: 12px; gap: 2px; }
.ac-summary-count { font-size: 1.8rem; font-weight: 700; line-height: 1.1; }
.ac-summary-label { font-size: 0.85rem; font-weight: 600; line-height: 1.2; }
@media print {
  .q-header, .q-drawer, .q-footer, .ac-no-print { display: none !important; }
  .q-page-container { padding: 0 !important; }
  .ac-card { break-inside: avoid; border-color: #999999; }
}
""" + "".join(
    f"""
.ac-kind-toggle .q-btn:nth-child({index}) .q-btn__content::before {{ content: "{REPORT_ICONS[kind]}"; color: {strong}; }}
.ac-kind-toggle .q-btn:nth-child({index}) {{ --q-primary: {strong}; }}
.ac-kind-toggle .q-btn:nth-child({index})[aria-pressed="true"] .q-btn__content::before {{ color: #FFFFFF; }}
.ac-kind-toggle .q-btn:nth-child({index}):not([aria-pressed="true"]):hover {{ background: {soft}; }}
"""
    for index, (kind, (soft, _, strong)) in enumerate(REPORT_COLORS.items(), start=1)
)


def apply_theme() -> None:
    """Call once at the top of every page."""
    ui.colors(
        primary=ACCENT,
        secondary=INK,
        accent=ACCENT_DARK,
        positive=ACCENT,
        negative=DANGER,
        warning=NOTE_INK,
        info=ACCENT,
    )
    ui.dark_mode(False)
    ui.add_css(CSS + VISIT_PREP_CSS)
