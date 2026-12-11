import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from html import escape
from typing import Literal

from ui.api_client import Me

GENERIC_SIGN_IN_ERROR = "Something went wrong signing you in. Please try again."

SIGN_IN_ERRORS = {
    "sign_in_failed": "We couldn't sign you in with Google. Please try again.",
    "email_not_verified": (
        "Google says your email address isn't verified. "
        "Please verify it with Google, then try again."
    ),
    "google_not_configured": (
        "Google sign-in isn't set up on this copy of AfterCare yet. "
        "For testing, use a test patient button below."
    ),
}


def error_message(code: str | None) -> str | None:
    """Turn the backend's error code into a friendly sentence. Never repeats the code itself."""
    if not code:
        return None
    return SIGN_IN_ERRORS.get(code, GENERIC_SIGN_IN_ERROR)


def describe_role(me: Me) -> str:
    roles = {patient.role for patient in me.patients}
    if "OWNER" in roles:
        return "You are signed in as the patient."
    if "AIDE" in roles:
        return "You are signed in as an aide."
    return "You are signed in."


def sign_in_url(backend_url: str) -> str:
    return f"{backend_url}/auth/login?next=/"


def dev_sign_in_form(backend_url: str, persona: str, label: str) -> str:
    """The development-only test login button (ADR-0037). The backend refuses it anywhere but
    a developer's own machine, so showing it is never what protects anything."""
    action = escape(f"{backend_url}/auth/dev-login", quote=True)
    return (
        f'<form method="post" action="{action}" style="width:100%">'
        f'<input type="hidden" name="persona" value="{escape(persona, quote=True)}">'
        '<button type="submit" class="ac-nbtn dashed">'
        f"{escape(label)}</button></form>"
    )


def sign_out_form(backend_url: str) -> str:
    """A plain form, so the browser itself posts to the backend and receives the cookie-clearing
    response (ADR-0033). Built only from our own configuration, never from user data."""
    action = escape(f"{backend_url}/auth/logout", quote=True)
    return (
        f'<form method="post" action="{action}" style="width:100%">'
        '<button type="submit" class="ac-nbtn">'
        "Sign out</button></form>"
    )


SECTION_ORDER = (
    "medicines",
    "allergies",
    "warning_signs",
    "follow_ups",
    "pending_results",
    "care_team",
    "diet_limits",
    "alerts",
)
SECTION_TITLES = {
    "medicines": "Your medicines",
    "warning_signs": "Warning signs",
    "follow_ups": "Follow-up visits",
    "care_team": "Who to call",
    "diet_limits": "Food and drink limits",
    "allergies": "Allergies",
    "pending_results": "Tests still waiting for results",
    "alerts": "Special notes",
}
STATUS_WORDS = {
    "NEW": "New",
    "CHANGED": "Changed",
    "STOPPED": "Stopped",
    "PAUSED": "Paused",
    "CONTINUED": "Keep taking as before",
    "AS_NEEDED": "Only when needed",
    "NOT_STATED": "Not stated",
}
TIER_WORDS = {"CALL_911": "Call 911", "CALL_CARE_TEAM": "Call your care team"}

# What the patient may correct on each kind of item. The words copied from the papers
# (source_quote) are never editable: they are the evidence the patient checks against.
EDIT_FIELDS: dict[str, list[tuple[str, str]]] = {
    "medicines": [
        ("dose", "Dose"),
        ("frequency", "How often"),
        ("timing", "Timing words in your papers (like “with breakfast”)"),
        ("change_note", "What changed"),
        ("end_date", "Last day (YYYY-MM-DD)"),
    ],
    "warning_signs": [("text", "Warning sign")],
    "follow_ups": [("what", "What"), ("when", "When"), ("with_whom", "With")],
    "care_team": [("name", "Name"), ("phone", "Phone"), ("hours", "Hours")],
    "diet_limits": [("text", "Limit")],
    "allergies": [("text", "Allergy")],
    "pending_results": [("what", "Test"), ("who_follows_up", "Who will tell you")],
    "alerts": [("text", "Note")],
}
OPTIONAL_FIELDS = {
    "dose",
    "frequency",
    "timing",
    "change_note",
    "end_date",
    "with_whom",
    "hours",
    "who_follows_up",
}
# An example in each empty box. Optional boxes may stay empty when the papers leave them out.
FIELD_PLACEHOLDERS = {
    "dose": "e.g. 40 mg",
    "frequency": "e.g. twice a day",
    "timing": "e.g. with breakfast",
    "change_note": "e.g. dose went up",
    "end_date": "e.g. 2026-12-31",
    "text": "As your papers say it",
    "what": "e.g. Heart clinic visit",
    "when": "e.g. in 1 week",
    "with_whom": "e.g. Dr. Rivera, Heart Center",
    "name": "e.g. Nurse line",
    "phone": "e.g. 555-123-4567",
    "hours": "e.g. 8 AM to 5 PM",
    "who_follows_up": "e.g. your heart doctor",
}


def optional_hint(section: str) -> str | None:
    """Names the boxes that may stay empty, so "leave it empty" is never vague."""
    labels = [label.split(" (")[0] for key, label in EDIT_FIELDS[section] if key in OPTIONAL_FIELDS]
    if not labels:
        return None
    names = labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]
    return f"{names} can stay empty if your papers do not say."


LONG_FIELDS = {"text", "change_note", "what", "who_follows_up"}
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# One phone number: digits, spaces and ( ) + . - , or capital letters in a vanity number such as
# 1-800-HEART-01. A trailing extension or menu choice is allowed ("ext 22", "option 2", "press 2").
_PHONE_PART = re.compile(r"(?:TTY\s*)?[\dA-Z\s()+.\-]+")
_PHONE_EXTRA = re.compile(
    r"\s*,?\s*(?:x|ext\.?|extension|option|opt\.?|press|#)\s*\d{1,6}\s*$", re.IGNORECASE
)
_PHONE_JOIN = re.compile(r"\s+(?:or|and)\s+|\s*[/;]\s*", re.IGNORECASE)
# Short service numbers that stand alone: 211, 311, 411, 511, 611, 711 (TTY relay), 811, 911, 988.
_SERVICE_NUMBER = re.compile(r"(?:TTY\s*)?(?:[2-9]11|988)")


_REPEATED_CHUNK = re.compile(r"([a-z]{2,4})\1{1,}[a-z]*\1", re.IGNORECASE)
_NO_VOWEL_RUN = re.compile(r"[b-df-hj-np-tv-xz]{6,}", re.IGNORECASE)
# "per sliding scale" is a real dose with no number in it; "½" is not matched by \d.
_NUMBER_WORDS = re.compile(
    r"\b(one|two|three|four|five|six|half|quarter|a|an|sliding scale)\b"
    r"|\d|[\u00bc-\u00be\u2150-\u215e]",
    re.IGNORECASE,
)
_MIXED_REPEAT = re.compile(r"([a-z0-9]{2,4})\1", re.IGNORECASE)
# Dose wording without a number that discharge papers really use ("PRN", "per sliding scale").
_DOSE_WITHOUT_AMOUNT = re.compile(
    r"\b(prn|as needed|as directed|sliding scale|per|see|varies|titrat\w*|taper\w*)\b",
    re.IGNORECASE,
)
TYPO_PROBLEM = "This doesn't look like words from your papers. Please check for typing mistakes."


def _is_mixed(chunk: str) -> bool:
    return any(char.isdigit() for char in chunk) and any(char.isalpha() for char in chunk)


def looks_like_typing_mistake(value: str) -> bool:
    """A rough check for keyboard mashing ("ergergerg", "23rf23rf", "qwrtzp"), not spelling.

    Real clinical notation mixes letters and digits ("q8h", "HbA1c", "CHA2DS2", "H1N1"), so
    mixing alone is not enough: it takes many switches, or switches plus a chunk typed twice in
    a row ("23rf23rf"). A long run of consonants is mashing in lowercase ("qwrtzp") but can be a
    real surname when written with a capital ("Mkrtchyan")."""
    for token in re.findall(r"[A-Za-z0-9]+", value):
        letter_digit_switches = sum(
            1 for a, b in zip(token, token[1:], strict=False) if a.isdigit() != b.isdigit()
        )
        repeat = _MIXED_REPEAT.search(token)
        if (
            # "40mg" and "B12" switch once; short notation such as "q8h", "A1c" and
            # "CHA2DS2" switch more, so only a long or very mixed token counts.
            letter_digit_switches >= 4
            or (letter_digit_switches >= 2 and len(token) > 8)
            or (repeat and _is_mixed(repeat.group(1)))  # "23rf23rf"
            or _REPEATED_CHUNK.search(token)
            or (_NO_VOWEL_RUN.search(token) and not token[0].isupper())
            or len(token) > 25  # longer than any medicine name
        ):
            return True
    return False


def looks_like_phone(value: str) -> bool:
    """One or more phone numbers ("555-123-4567 or 555-987-6543"), each with 7 to 15 digits or
    letters, an optional extension or menu choice, or a short service number such as 988."""
    numbers = _PHONE_EXTRA.sub("", value.strip())
    parts = [part.strip() for part in _PHONE_JOIN.split(numbers) if part.strip()]
    if not parts:
        return False
    for part in parts:
        if _SERVICE_NUMBER.fullmatch(part):
            continue
        if not _PHONE_PART.fullmatch(part):
            return False
        keys = [char for char in part if char.isdigit() or char.isupper()]
        if not 7 <= len(keys) <= 15 or sum(char.isdigit() for char in part) < 3:
            return False
    return True


def field_problem(key: str, raw: str | None, original: str | None = None) -> str | None:
    """A plain-words problem with one box on the confirm screen, or None if it is fine.

    `original` is what the papers said: unchanged words are never called a typing mistake."""
    value = (raw or "").strip()
    unchanged = value == (original or "").strip()
    if not value:
        return None if key in OPTIONAL_FIELDS else "Please fill this in, or remove the item."
    if unchanged:
        # "Looks right" re-checks every box: the papers' own words, such as "988" or
        # "TTY 711", must never block the step or force the patient to retype them.
        return None
    limit = 500 if key in LONG_FIELDS else 200
    if len(value) > limit:
        return f"Please keep this under {limit} letters."
    if key == "end_date":
        try:
            ok = bool(_DATE.fullmatch(value)) and date.fromisoformat(value) is not None
        except ValueError:
            ok = False
        if not ok:
            return "Use a real date like 2026-12-31, or pick one from the calendar."
    if key == "phone" and not looks_like_phone(value):
        return "Use a phone number like 555-123-4567."
    if key in ("end_date", "phone"):
        return None
    if looks_like_typing_mistake(value):
        return TYPO_PROBLEM
    has_amount = _NUMBER_WORDS.search(value) or any(char.isnumeric() for char in value)
    if key == "dose" and not (has_amount or _DOSE_WITHOUT_AMOUNT.search(value)):
        return "A dose needs an amount, like 40 mg or one tablet."
    return None


def hours_text(opens: str | None, closes: str | None) -> str | None:
    """The words a picked opening and closing time put in the Hours box."""
    return f"{opens} to {closes}" if opens and closes else None


# Every half hour, for the Hours picker's two dropdowns.
HALF_HOURS = [
    f"{(hour % 12) or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"
    for hour in range(24)
    for minute in (0, 30)
]


SELECT_FIELDS: dict[str, tuple[str, dict[str, str]]] = {
    "medicines": ("status", STATUS_WORDS),
    "warning_signs": ("tier", TIER_WORDS),
}

# The reading steps in the order the backend runs them (the names are the job's step names).
PROGRESS_STEPS = (
    ("ingest", "Reading your pages"),
    ("extract", "Finding your medicines and details"),
    ("check_quotes", "Checking each item against your papers"),
    ("normalize", "Tidying up"),
)
NOT_FOUND_WARNING = (
    "We could not find these exact words in your papers. Please check this one carefully."
)


def step_states(status: str, step: str | None) -> list[str]:
    """done / active / pending for each reading step. `step` is the last step the job finished."""
    names = [name for name, _ in PROGRESS_STEPS]
    if status == "SUCCEEDED" or step == "done":
        return ["done"] * len(names)
    finished = names.index(step) + 1 if step in names else 0
    return [
        "done" if index < finished else "active" if index == finished else "pending"
        for index in range(len(names))
    ]


def item_headline(section: str, data: dict) -> str:
    if section == "medicines":
        return data.get("name_as_written", "")  # the dose and how often have their own big tiles
    if section == "follow_ups":
        return data.get("what", "")
    if section == "care_team":
        return data.get("name", "")
    if section == "pending_results":
        return data.get("what", "")
    return data.get("text", "")


# The papers' "with" field holds the place, the doctor, or both ("A. Rivera, MD, Heart Center").
WHERE_LABEL = "Where or with whom"


def _labelled(label: str, value: str | None) -> str | None:
    return f"{label}: {value}" if value else None


def item_lines(section: str, data: dict) -> list[str]:
    """The details under an item's headline, in plain words."""
    lines: list[str] = []
    if section == "medicines":
        lines += [change_line(data.get("change_note"), data.get("status"))]
        if data.get("end_date"):
            lines.append(f"Last day: {data['end_date']}")
    elif section == "follow_ups":
        lines += [
            _labelled("When", data.get("when")),
            _labelled(WHERE_LABEL, data.get("with_whom")),
        ]
    elif section == "care_team":
        lines += [data.get("phone"), data.get("hours")]
    elif section == "pending_results":
        lines += [data.get("who_follows_up")]
    return [line for line in lines if line]


def item_chip(section: str, data: dict) -> tuple[str, str] | None:
    """(words, kind) for the colored chip on an item: a medicine's status or a warning's urgency."""
    key, words = {"medicines": ("status", STATUS_WORDS), "warning_signs": ("tier", TIER_WORDS)}.get(
        section, (None, {})
    )
    value = data.get(key) if key else None
    return (words[value], value) if value in words else None


def quote_note(quote_status: str) -> str | None:
    return NOT_FOUND_WARNING if quote_status == "not_found" else None


INJECTION_HEADLINE = (
    "Some lines in your papers look like instructions to a computer program, not to you. "
    "AfterCare ignores them: they are left out of everything it searches, reads and answers "
    "from. Please look at them in your papers."
)


def injection_notice(flags: Sequence) -> tuple[str, list[str]] | None:
    """The headline and one line for each flagged line (page and words), or None."""
    shown = list(dict.fromkeys((flag.page, flag.excerpt) for flag in flags))
    if not shown:
        return None
    lines = [
        f"Page {page}: \u201c{excerpt}\u201d" if excerpt else f"Page {page}"
        for page, excerpt in sorted(shown)
    ]
    return INJECTION_HEADLINE, lines


def apply_edits(data: dict, edits: dict[str, str]) -> dict | None:
    """The item's data with the patient's changes, or None if nothing changed.

    A blank answer clears an optional field and leaves a required one as it was."""
    changed = dict(data)
    for key, raw in edits.items():
        value = (raw or "").strip()
        if value:
            changed[key] = value
        elif key in OPTIONAL_FIELDS:
            changed[key] = None
    return changed if changed != data else None


# (icon, title, text, coming soon?) for the three cards under the sign-in box.
HOW_IT_WORKS = (
    ("upload_file", "Upload your papers", "Choose the PDF you were given at the hospital.", False),
    (
        "fact_check",
        "Check what we found",
        "Confirm each medicine and detail, side by side with your papers.",
        False,
    ),
    (
        "auto_stories",
        "Understand and plan",
        "A plain-language summary, a medicine schedule, and reminders.",
        False,
    ),
)


def calendar_url(backend_url: str, patient_id: str, titles: str = "private") -> str:
    """The calendar file is a plain link: the browser sends its own cookie and saves the file."""
    return f"{backend_url}/patients/{patient_id}/schedule.ics?titles={titles}"


def medicine_title(name: str, dose: str | None) -> str:
    return f"{name} {dose}" if dose else name


def also_called(other_names: list[str]) -> str | None:
    names = [name for name in other_names if name]
    return f"Also called {', '.join(names)}" if names else None


def medicine_name_line(data: dict) -> str:
    """The name as written with its other names in brackets: "furosemide (LASIX)"."""
    name = data.get("name_as_written", "")
    others = [other for other in data.get("other_names") or [] if other]
    return f"{name} ({', '.join(others)})" if others else name


# The papers often start a change note with the status ("CHANGED: dose increased"), which the
# card's colored chip already says. Only that same word is left out, and only when a colon or a
# spaced dash follows it: "Stop: metoprolol" on a CHANGED card and "New-onset" stay as written.
_STATUS_WORDS = {
    "NEW": r"new",
    "CHANGED": r"changed?",
    "STOPPED": r"stop(?:ped)?",
    "PAUSED": r"paused?",
    "CONTINUED": r"continued?",
    "AS_NEEDED": r"as[ _]needed",
    "NOT_STATED": r"not[ _]stated",
}


def change_line(change_note: str | None, status: str | None = None) -> str | None:
    note = (change_note or "").strip()
    words = _STATUS_WORDS.get((status or "").upper())
    if words:
        prefix = re.compile(rf"^(?:{words})(?:\s*:|\s+[-\u2013](?=\s))\s*", re.IGNORECASE)
        note = prefix.sub("", note).strip()
    return f"What changed: {note}" if note else None


def end_date_note(end_date: str | None) -> str | None:
    """ "Until Nov 20" for a fixed course, or nothing."""
    if not end_date:
        return None
    try:
        day = date.fromisoformat(end_date)
    except ValueError:
        return None
    return f"Until {day.strftime('%b')} {day.day}, {day.year}"


def ended_note(end_date: str | None) -> str | None:
    """ "Ended on Nov 22, 2026" for a course whose last day has passed."""
    note = end_date_note(end_date)
    return note.replace("Until", "Ended on", 1) if note else None


COURSE_ENDED_CONFIRM = (
    "The last day in your papers has already passed. After you confirm, this shows as finished "
    "and has no reminders."
)
NEEDS_LAST_DAY_CONFIRM = (
    "Your papers say how long to take this, but not the last day. Add the last day under "
    "“Fix it”. Until you do, it stays out of your calendar."
)
FINISHED_NOTE = "The last day in your papers has passed. These are not on your schedule."
NEEDS_LAST_DAY_NOTE = (
    "Your papers give a length of time but no last day, so these have no calendar reminders. "
    "Ask your care team or your pharmacist for the last day."
)


# --- people who can help (ADR-0060) ---

ACCESS_TITLE = "People who can help you"
ACCESS_LEAD = (
    "An aide can see your medicine schedule and, if you choose, gets an email when AfterCare "
    "thinks you may need help. They see nothing else: not your summary, questions or papers."
)
ACCESS_SAME_LOGIN = (
    "Anyone who signs in with your own Google account is treated as you. Your aide uses their own."
)
INVITE_HOW = (
    "AfterCare does not email the invitation. Tell your aide yourself. They sign in with the "
    "Google address you enter here, and the invitation shows on their home page. Use the exact "
    "address they sign in with."
)
INVITE_LABEL = "Their Google email address"
INVITE_BUTTON = "Invite"
INVITE_SENT = "Invited. Tell them to sign in and accept."
ALERTS_EXPLAINER = (
    "An alert is a short email with no health details: it says you may need help and to call or "
    "check on you. You always see the 911 or care team message first."
)
ALERT_EMERGENCY_LABEL = "Email them if I may be having an emergency"
ALERT_CARE_TEAM_LABEL = "Also email them when I need my care team soon (more emails)"
TEST_BUTTON = "Send a test email"
TEST_SENT = "Test email sent. Ask them to check their inbox and spam folder."


# --- prepare for your visit: the report form ---
# Wording chosen after external-user sessions (docs/assignment/user-sessions.md, Users 5-7):
# no tester recorded a dose as a dose, and "Review before saving" / "Start a new report" and
# the blank date box confused them.

REPORT_KINDS = {
    "SYMPTOM": "A symptom",
    "DOSE": "A medicine I took or missed",
    "QUESTION": "A question for my doctor",
}
REPORT_KIND_PROMPT = "What do you want to record?"
DOSE_HINT = 'Took or missed a medicine? Choose "A medicine I took or missed" above.'
WHEN_LABEL = "When it happened (optional)"
WHEN_HINT = (
    "Leave this blank if it happened just now. If it happened earlier, choose the date and time. "
    "Times use this device's time zone."
)
REVIEW_REPORT = "Review report"
CLEAR_FORM = "Clear form"
CHECK_REPORT_TITLE = "Check your report"
CONFIRM_SAVE = "Save report"
TEST_FAILED = "The email could not be sent. Check the email settings, then try again."
REMOVE_AIDE = "Remove access"
CANCEL_INVITE = "Cancel invitation"
NO_AIDES = "Nobody can see your schedule yet."
PENDING_TITLE = "You have been invited"
ACCEPT_BUTTON = "Accept"
HELPING_TITLE = "People you help"
HELPING_NOTE = "You can see their schedule. You will get an email if they choose to share alerts."


def pending_invite_text(invited_by: str) -> str:
    return f"{invited_by} invited you to see their medicine schedule as an aide."


def aide_banner(owner_name: str) -> str:
    who = f"{owner_name}'s" if owner_name else "this person's"
    return f"You are viewing {who} schedule as an aide. You can see it, but not change it."


def alerts_summary(tier1: bool, tier2: bool) -> str:
    if tier1 and tier2:
        return "Emergencies and care team questions"
    if tier1:
        return "Emergencies only"
    if tier2:
        return "Care team questions only"
    return "No alerts"


def expires_note(expires_at: str) -> str:
    """ "Expires Dec 7" from the backend's timestamp, or nothing if it cannot be read."""
    try:
        day = date.fromisoformat(expires_at[:10])
    except ValueError:
        return ""
    return f"Expires {day.strftime('%b')} {day.day}"


def helps_with(patients: Sequence) -> list:
    """The patients this person helps as an aide, in the order the backend gave them."""
    return [patient for patient in patients if patient.role == "AIDE"]


def visit_when(when: str, with_whom: str | None) -> str:
    return f"{when}, with {with_whom}" if with_whom else when


SCHEDULE_TIP = (
    "Times start as suggestions from your papers. "
    "Choose your own in “Set up your reminders”, and the calendar file will use them."
)
NEEDS_TIMING_NOTE = (
    "Your papers don't say a clear time of day for these, so they are not in the calendar yet. "
    "The patient chooses their times in “Set up your reminders”."
)
CALENDAR_REDOWNLOAD = "If you change your papers, download the calendar file again."


def clock_label(hhmm: str) -> str:
    """ "08:00" becomes "8:00 AM"."""
    hour, minute = (int(part) for part in hhmm.split(":"))
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12}:{minute:02d} {suffix}"


# --- planning (ADR-0042) -----------------------------------------------------------------

PLAN_INTRO = (
    "Choose when you take each medicine and what you will do about each visit. "
    "These are your choices, not your papers. Your papers stay as they are."
)
VISIT_KIND_NOTES = {
    "booked_time": "Your papers give a date and a time. Check that they are right.",
    "date_only": "Your papers give a date but no time. Add the time if you know it.",
    "window": "Your papers give a window of time, not one time. Pick when you plan to go.",
    "no_date": "Your papers don't give a date. You still need to call to book this visit.",
}
TIMES_NOTE_FIXED = "Your papers say {phrase} a day, so pick {count}."
TIMES_NOTE_FREE = "Your papers don't say a clear time. Add the times you will take it, or none."
PLAN_SAVED = "Saved. Your schedule and calendar file now use your choices."
BOOKED, NOT_BOOKED = "BOOKED", "NOT_BOOKED"


def format_day(iso_day: str | None) -> str:
    """ "2026-10-20" becomes "Tue, Oct 20, 2026"."""
    if not iso_day:
        return ""
    try:
        day = date.fromisoformat(iso_day)
    except ValueError:
        return iso_day
    return f"{day.strftime('%a, %b')} {day.day}, {day.year}"


def times_note(times_needed: int | None) -> str:
    if not times_needed:
        return TIMES_NOTE_FREE
    phrase = "1 time" if times_needed == 1 else f"{times_needed} times"
    return TIMES_NOTE_FIXED.format(phrase=phrase, count=times_needed)


# --- reminder times, asked as one question for each part of the day (ADR-0057) ---

SLOT_ORDER = ("MORNING", "MIDDAY", "EVENING", "BEDTIME")
SLOT_WORDS = {
    "MORNING": "morning",
    "MIDDAY": "midday",
    "EVENING": "evening",
    "BEDTIME": "bedtime",
}
# The dropdown's first and last time for each part of the day. The server checks the same
# windows (app/summary/reminder_time.py); a test keeps the two equal.
SLOT_WINDOWS = {
    "MORNING": ("05:00", "11:30"),
    "MIDDAY": ("11:00", "15:00"),
    "EVENING": ("16:00", "20:30"),
    "BEDTIME": ("20:00", "23:30"),
}
STEP_MINUTES = 30
# The server's suggestion for each part of the day, so a medicine's suggested time says which
# part of the day its dose belongs to.
SUGGESTED_SLOT = {"08:00": "MORNING", "13:00": "MIDDAY", "18:00": "EVENING", "21:00": "BEDTIME"}
SLOT_DEFAULT_TIME = {slot: hhmm for hhmm, slot in SUGGESTED_SLOT.items()}
SAME_AS_ABOVE = "Same as above"
SAME_VALUE = ""
WORDS_LABEL = "Or tell me in your own words"
WORDS_HINT = "For example: around 7:30. If this might be an emergency, call 911 now."
WORDS_BUTTON = "Use this"
WORDS_NO_TIME = "I could not find a time in that. Please pick one from the list."
WORDS_UNAVAILABLE = "I could not read that just now. Please pick a time from the list."
DIFFERENT_TIME = "One of these at a different time?"
FREE_MEDICINE_QUESTION = "At what times do you take {title}?"


def _minutes(hhmm: str) -> int:
    hour, minute = (int(part) for part in hhmm.split(":"))
    return hour * 60 + minute


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def time_options(slot: str) -> dict[str, str]:
    """The dropdown for one part of the day: {"08:00": "8:00 AM", ...} in 30-minute steps."""
    first, last = (_minutes(edge) for edge in SLOT_WINDOWS[slot])
    return {_hhmm(m): clock_label(_hhmm(m)) for m in range(first, last + 1, STEP_MINUTES)}


def time_question(slot: str) -> str:
    return (
        f"When do you usually take your {SLOT_WORDS[slot]} medicines, "
        "so I can set your reminders?"
    )


@dataclass(frozen=True)
class DoseSpot:
    """One dose of one medicine, and the time it currently has."""

    item_id: str
    dose_index: int
    title: str
    time: str


@dataclass(frozen=True)
class DoseGroup:
    slot: str
    spots: tuple[DoseSpot, ...]

    @property
    def default(self) -> str:
        """The time most of the group's doses already have, else the usual time for the part of
        the day. Only a time on the dropdown counts; any other stays that dose's own."""
        options = time_options(self.slot)
        known = [spot.time for spot in self.spots if spot.time in options]
        if known:
            return max(sorted(set(known)), key=known.count)
        return SLOT_DEFAULT_TIME[self.slot]

    def own_time(self, spot: "DoseSpot") -> str | None:
        """A dose's time when it differs from the group's, else None."""
        return spot.time if spot.time != self.default else None

    def choices_for(self, spot: "DoseSpot") -> dict[str, str]:
        """The dropdown for one dose: the usual times, plus its own time if not among them."""
        options = time_options(self.slot)
        if spot.time not in options:
            options[spot.time] = f"{clock_label(spot.time)} (your earlier choice)"
        return options


def dose_groups(lines: Sequence) -> tuple[list[DoseGroup], list]:
    """Medicines whose papers fix how many times a day go into one group for each part of the day.

    Returns (groups in the order of the day, medicines the papers leave open)."""
    by_slot: dict[str, list[DoseSpot]] = {}
    open_lines = []
    for line in lines:
        slots = [SUGGESTED_SLOT.get(suggested) for suggested in line.suggested_times]
        if not line.times_needed or len(slots) != line.times_needed or None in slots:
            open_lines.append(line)
            continue
        title = medicine_title(line.name, line.dose)
        for index, slot in enumerate(slots):
            current = line.times[index] if index < len(line.times) else line.suggested_times[index]
            by_slot.setdefault(slot, []).append(DoseSpot(line.item_id, index, title, current))
    groups = [DoseGroup(slot, tuple(by_slot[slot])) for slot in SLOT_ORDER if by_slot.get(slot)]
    return groups, open_lines


def medicine_times_from_choices(
    lines: Sequence, choices: dict[tuple[str, int], str], open_times: dict[str, list[str]]
) -> dict[str, list[str]]:
    """The times to save for each medicine, in dose order: the patient's dropdown choices for the
    medicines the papers fix, and the time boxes for the ones they leave open."""
    result: dict[str, list[str]] = {}
    for line in lines:
        if line.item_id in open_times:
            result[line.item_id] = open_times[line.item_id]
        else:
            result[line.item_id] = [
                choices[(line.item_id, index)] for index in range(len(line.suggested_times))
            ]
    return result


def visit_start_state(line) -> dict[str, str]:
    """What the form starts with for one visit: their saved choice, else what the papers gave."""
    if line.chosen:
        return {
            "status": line.status or BOOKED,
            "date": line.date or "",
            "time": line.time or "",
            "call_on": line.call_on or "",
        }
    if line.kind == "no_date":
        return {"status": NOT_BOOKED, "date": "", "time": "", "call_on": ""}
    return {
        "status": BOOKED,
        "date": line.papers_date or "",
        "time": line.papers_time or "",
        "call_on": "",
    }


def build_plan_payload(
    medicine_times: dict[str, list[str]], visits: dict[str, dict[str, str]]
) -> dict:
    """The body for PUT /plan. Blank boxes are left out; the server checks everything else."""
    return {
        "medicines": [
            {"item_id": item_id, "times": [value for value in times if value]}
            for item_id, times in medicine_times.items()
        ],
        "visits": [
            (
                {
                    "item_id": item_id,
                    "status": BOOKED,
                    "date": state["date"] or None,
                    "time": state["time"] or None,
                }
                if state["status"] == BOOKED
                else {
                    "item_id": item_id,
                    "status": NOT_BOOKED,
                    "call_on": state["call_on"] or None,
                }
            )
            for item_id, state in visits.items()
        ],
    }


def visit_when_text(line) -> str:
    """What to show for a visit: the patient's choice if they made one, else the papers' words."""
    if line.status == NOT_BOOKED:
        base = "Not booked yet"
        return (
            f"{base}. Reminder to call on {format_day(line.call_on)}."
            if line.call_on
            else (f"{base}.")
        )
    if line.chosen and line.date:
        text = format_day(line.date)
        return f"{text} at {clock_label(line.time)}" if line.time else f"{text} (all day)"
    return visit_when(line.when, line.with_whom)


# --- the stricter check of medicines (ADR-0042) ------------------------------------------

MISSING_FACT = "Not stated in your papers"
NO_SCHEDULE_FACTS = {"STOPPED": "Stopped, no schedule", "PAUSED": "Paused, no schedule"}
FLAGGED_CHIP = "Check this one"
CHANGED_CHIP = "You changed this"
MEDICINE_FIX_TITLE = "Something is different on my papers"
MEDICINE_QUESTION = "Does this match your papers?"
REMOVE_INFO_LABEL = "What does Remove do?"
DATE_PICKER_LABEL = "Pick a date"
HOURS_PICKER_LABEL = "Pick opening hours"
FIX_PROBLEM = "Please fix the boxes marked in red first."
CARD_GUIDE_TITLE = "What each card shows"
CARD_GUIDE = (
    ("description", "One thing from your papers, like a medicine, and its details."),
    ("menu_book", "The page in your papers where it is, so you can check it."),
    ("check_circle", "Looks right keeps it. Remove takes it out of AfterCare only."),
    ("edit", "Something different? Open the box at the bottom to fix it."),
    ("lock", "Your papers never change."),
)
MEDICINE_FIX_WARNING = (
    "Only change this if your papers say something different. "
    "You will choose your own reminder times next, on your Schedule page."
)
VISIT_CONFIRM_NOTE = (
    "Check the words only. After you confirm, you will choose dates, times and reminders "
    "for your visits."
)
CONFIRMED_NEXT = "Next, choose when you take each medicine and plan your visits."


def medicine_facts(data: dict) -> list[tuple[str, str, bool]]:
    """(label, value, missing) for the two facts a wrong reading makes dangerous."""
    how_often = " ".join(part for part in (data.get("frequency"), data.get("timing")) if part)
    dose = data.get("dose") or ""
    no_schedule = NO_SCHEDULE_FACTS.get(data.get("status"))
    if not how_often and no_schedule:
        # A stopped or paused medicine has no schedule, so a blank here is expected, not a gap.
        return [("Dose", dose or MISSING_FACT, not dose), ("How often", no_schedule, False)]
    return [
        ("Dose", dose or MISSING_FACT, not dose),
        ("How often", how_often or MISSING_FACT, not how_often),
    ]


def needs_close_look(quote_statuses: list[str]) -> str | None:
    """A line for the top of the screen when some items' exact words were not in the papers."""
    count = sum(1 for status in quote_statuses if status == "not_found")
    if not count:
        return None
    noun = "item needs" if count == 1 else "items need"
    return f"{count} {noun} a close look. We could not find the exact words in your papers."


# --- the confirmation screen, one step at a time (ADR-0052) ---

# Where one wrong value is dangerous, each item is its own step. The rest are checked together:
# each item still shows its quote and can be fixed or removed on its own.
PER_ITEM_SECTIONS = ("medicines", "allergies", "follow_ups", "pending_results")
STEP_NAMES = {
    "medicines": "Medicine",
    "allergies": "Allergy",
    "follow_ups": "Visit or test",
    "pending_results": "Test waiting for results",
}
GROUP_OK = "These match my papers"
GROUP_INTRO = {
    "warning_signs": (
        "Your papers list these signs to watch for at home. Read each one, and check that the "
        "colored label says the same thing as your papers."
    ),
    "care_team": (
        "These are the people your papers say to call. Check each name and phone number "
        "against your papers."
    ),
    "diet_limits": "Your papers list these food and drink limits. Check each one against them.",
    "alerts": "Your papers include these notes. Read each one and check it matches.",
}
GROUP_ICONS = {
    "warning_signs": "health_and_safety",
    "care_team": "call",
    "diet_limits": "restaurant",
    "alerts": "sticky_note_2",
}
# What each warning label means, in the papers' own terms: no advice of AfterCare's own.
TIER_KEY = (
    ("CALL_911", "Your papers say to call 911 for these."),
    ("CALL_CARE_TEAM", "Your papers say to call your care team for these."),
)

# Where the patient is told something, not asked to verify a value, so the honest thing to
# confirm is that they have read it (ADR-0056).
READ_UNDERSTOOD = "I have read and understand"
READ_AND_UNDERSTAND_SECTIONS = ("allergies", "warning_signs", "alerts")
LOOKS_RIGHT = "Looks right"


def keep_label(section: str) -> str:
    """The words on the button that keeps one item."""
    return READ_UNDERSTOOD if section in READ_AND_UNDERSTAND_SECTIONS else LOOKS_RIGHT


def group_ok_label(section: str) -> str:
    """The words on the button that keeps a whole group."""
    return READ_UNDERSTOOD if section in READ_AND_UNDERSTAND_SECTIONS else GROUP_OK


# --- the Recommendations page: the papers' food and drink limits, to come back to ---
RECOMMENDATIONS_TITLE = "Recommendations"
RECOMMENDATIONS_LEAD = (
    "Food and drink limits from your papers, in the words your papers use. "
    "AfterCare does not add to them."
)
FOOD_AND_DRINK_TITLE = "Food and drink"
RECOMMENDATIONS_EMPTY = "Your papers do not list any food or drink limits."
SUMMARY_FOOD_LINK = (
    "Your food and drink limits are on the Recommendations page, to read whenever you like."
)
_PAPERS_SAY = "Your papers say: "


def recommendation_text(summary_line: str) -> str:
    """A Summary line without its "Your papers say:" lead-in and closing full stop.

    The limit itself is the papers' own words, so nothing else is changed."""
    text = summary_line.removeprefix(_PAPERS_SAY)
    return text[:-1] if text.endswith(".") and not text.endswith("..") else text


REMOVE_NOTE = (
    "Remove only takes this out of AfterCare. Your papers stay as they are. Anything you remove "
    "or fix is listed on your Summary under “Changes need checking”."
)
REVIEW_TITLE = "Almost done"
REVIEW_LEAD = "Here is what you decided. You can go back to change any of it."


@dataclass(frozen=True)
class Step:
    kind: Literal["item", "group"]
    section: str
    label: str
    item_ids: tuple[str, ...]


def build_steps(items: Sequence) -> list[Step]:
    """The steps the patient moves through, in the order of SECTION_ORDER."""
    steps: list[Step] = []
    for section in SECTION_ORDER:
        ids = tuple(item.id for item in items if item.section == section)
        if not ids:
            continue
        if section in PER_ITEM_SECTIONS:
            steps += [Step("item", section, STEP_NAMES[section], (item_id,)) for item_id in ids]
        else:
            steps.append(Step("group", section, SECTION_TITLES[section], ids))
    return steps


def step_heading(number: int, total: int, label: str) -> str:
    return f"Step {number} of {total} · {label}"


def review_counts(decisions: dict[str, str | None], fixed: set[str]) -> tuple[int, int, int]:
    """(looks right, fixed, removed). A fixed item is one the patient kept after changing it."""
    removed = sum(1 for value in decisions.values() if value == "remove")
    kept_and_fixed = sum(1 for key, value in decisions.items() if value == "keep" and key in fixed)
    kept = sum(1 for value in decisions.values() if value == "keep") - kept_and_fixed
    return kept, kept_and_fixed, removed


# --- lines with a dose that were not extracted (ADR-0051) ---

MISSED_TITLE = "We may have missed something"
MISSED_INTRO = (
    "These lines in your papers mention a dose, but they are not in the list we found. "
    "Please look at them in your papers. If one is a medicine, ask your pharmacist or your "
    "care team about it. Then tick the box below to confirm."
)
MISSED_TICK = "I looked at these lines in my papers"
MISSED_SUMMARY_TITLE = "Lines to double-check"
MISSED_SUMMARY_INTRO = (
    "When you confirmed your papers, these lines mentioned a dose but were not in your "
    "medicine list. If one is a medicine, ask your pharmacist or your care team about it."
)


def missed_line_label(page: int, excerpt: str) -> str:
    return f"Page {page}: “{excerpt}”"


# --- the Summary page ---


def confirmed_note(confirmed_at: str | None) -> str:
    """The line that says the patient checked these items, and when."""
    try:
        day = datetime.fromisoformat(confirmed_at).strftime("%B %d, %Y").replace(" 0", " ")
    except (TypeError, ValueError):
        return "You checked and confirmed these medicines."
    return f"You checked and confirmed these medicines on {day}."


def medicine_card_chip(status: str, as_needed: bool) -> tuple[str, str] | None:
    """(words, kind) for a medicine card. A stopped or paused one keeps its own word."""
    kind = "AS_NEEDED" if as_needed and status not in ("STOPPED", "PAUSED") else status
    return (STATUS_WORDS[kind], kind) if kind in STATUS_WORDS else None


def ask_about_question(name: str) -> str:
    return f"What is {name} for?"


# --- the Ask page ---

MAX_QUESTION_CHARS = 500  # must match Settings.max_question_chars in app/config.py
ASK_INTRO = "Short answers supported by your confirmed uploaded papers."
EMERGENCY_BANNER = "If this might be an emergency, call 911 now."
ASK_DISCLAIMER = "AfterCare explains your papers. It is not medical advice and cannot diagnose."
ASK_WAITING = "Looking through your papers..."
ASK_UNAVAILABLE = "AfterCare couldn't answer just now. Please try again in a moment."
ASK_EXAMPLES = (
    "What is each of my medicines for?",
    "Which medicine is new?",
    "When should I call my care team?",
)
ANSWER_TAG = re.compile(r"\[([DLTS]\d+)\]")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
# A little pill-shaped label. Inline, so the page needs no new style rules. It sits on the white
# answer card, so it uses the sheet colors (theme PRIMARY_SOFT / PRIMARY_DARK), not the mint
# accent meant for the dark backdrop, which was nearly invisible there.
CITE_STYLE = (
    "display:inline-block;margin-left:.35rem;padding:.05rem .55rem;border-radius:999px;"
    "font-size:.78rem;font-weight:600;background:#E0F2EC;color:#0A4F41;white-space:nowrap"
)


EVIDENCE_TITLE = "See the original wording in your papers"


def medicine_page_line(page: object) -> str:
    return f"Page {page} of your papers"


def evidence_heading(page: int) -> str:
    return f"From your papers, page {page}"


def citation_labels(citations: list) -> dict[str, str]:
    """Source ID -> the words its label shows. Any ID not listed here shows no label."""
    return {citation.id: citation.label for citation in citations}


# The backend's fixed note after an answer when the patient edited a confirmed item (ADR-0066,
# app/documents/changes.py EDITED_ITEMS_NOTE). It is shown in its own box, apart from the answer.
EDITED_NOTE_START = "You changed some details from your papers."


def answer_html(text: str, labels: dict[str, str]) -> str:
    """The answer as safe HTML: everything is escaped first, then **bold** and [D1] tags are made.

    Paragraphs (split at blank lines) become <p>; runs of "- " lines become one list, so a
    medicine-by-medicine answer reads as rows; the edited-details note gets its own box.
    A tag with no known label is dropped, so a patient never sees a bare code like [D7].
    """
    safe = _BOLD.sub(r"<b>\1</b>", escape(text))

    def tag(match: re.Match) -> str:
        label = labels.get(match.group(1))
        return f'<span style="{CITE_STYLE}">{escape(label)}</span>' if label else ""

    safe = ANSWER_TAG.sub(tag, safe)
    parts: list[str] = []
    items: list[str] = []
    for block in (b.strip() for b in re.split(r"\n\s*\n", safe)):
        if not block:
            continue
        lines = block.split("\n")
        if all(line.startswith("- ") for line in lines):
            items += [line[2:] for line in lines]
            continue
        if items:
            parts.append(_list_html(items))
            items = []
        css = "ac-answer-note" if block.startswith(escape(EDITED_NOTE_START)) else ""
        parts.append(f'<p class="{css}">' if css else "<p>")
        parts[-1] += block.replace("\n", "<br>") + "</p>"
    if items:
        parts.append(_list_html(items))
    return "".join(parts)


def _list_html(items: list[str]) -> str:
    return '<ul class="ac-answer-list">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>"
