import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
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
    "diet_limits": "Food, drink and other care instructions",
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
# When the papers give the course's length, the first day at home is enough (ADR-0078).
NEEDS_FIRST_DAY_CONFIRM = (
    "Your papers say how long to take this, but not the last day. Enter your first dose at "
    "home below. Until then, it stays out of your calendar."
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

# Visit prep as four steps, after common patient guidance: write down what happened since you got
# home (when it started, how bad it is, what helps), write your two or three most important
# questions, and bring the list (NHS "What to ask your doctor"; AHRQ QuestionBuilder).
VISIT_PREP_TITLE = "Get ready for your next visit"
VISIT_PREP_LEAD = (
    "Use this page before an appointment. Note what has happened since you got home and the "
    "questions you want to ask, then bring it with you. AfterCare does not send it to anyone."
)
VISIT_PREP_STEPS = (
    ("Check your visits", "From your papers"),
    ("Note what happened", "Symptoms and doses"),
    ("Write your questions", "For your care team"),
    ("Bring it with you", "Print or show on your phone"),
)
STEP_VISITS_TITLE = "Your visits"
STEP_VISITS_NOTE = (
    "These come word for word from your papers. Check the date, place and what to bring."
)
STEP_HAPPENED_TITLE = "What has happened since you got home"
STEP_HAPPENED_NOTE = (
    "Your care team will want to know how you have been. Add a symptom, or a medicine you took or "
    "missed. These are your own notes: they do not change your medicine instructions or reminders."
)
HAPPENED_KINDS = {"SYMPTOM": "A symptom", "DOSE": "A medicine I took or missed"}
SYMPTOM_LABEL = "Describe the symptom"
SYMPTOM_HINT = "Say when it started, how bad it is, and what makes it better or worse."
STEP_QUESTIONS_TITLE = "Questions to ask"
STEP_QUESTIONS_NOTE = (
    "Write your two or three most important questions first. Tap a suggestion to start with it, "
    "then change the words if you like."
)
QUESTION_LABEL = "Your question"
# Ask Me 3 (Institute for Healthcare Improvement) plus two common follow-up questions.
SUGGESTED_QUESTIONS = (
    "What is my main problem?",
    "What do I need to do?",
    "Why is it important for me to do this?",
    "How and when will I get my test results?",
    "Who should I call if I have questions after this visit?",
)
SUGGESTED_SOURCE = (
    "The first three are the Ask Me 3 questions from the Institute for Healthcare Improvement."
)
STEP_BRING_TITLE = "Bring this to your visit"
STEP_BRING_NOTE = (
    "Print this page or show it on your phone. Bring your discharge papers and all your medicine "
    "bottles too."
)
PRINT_PAGE = "Print or save as PDF"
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
    "Their times are chosen in “Set up your reminders” below."
)
CALENDAR_REDOWNLOAD = "If you change your papers, download the calendar file again."


def clock_label(hhmm: str) -> str:
    """ "08:00" becomes "8:00 AM"."""
    hour, minute = (int(part) for part in hhmm.split(":"))
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12}:{minute:02d} {suffix}"


# --- this week, day by day (the owner's calendar view) -----------------------------------

WEEK_TITLE = "This week"
WEEK_LEAD = "Each day at your own times. Courses stop on their last day."
WEEK_EMPTY_DAY = "Nothing at a set time"


@dataclass(frozen=True)
class WeekSlot:
    label: str  # "Morning"
    time: str  # "8:00 AM"
    medicines: tuple[str, ...]


@dataclass(frozen=True)
class WeekDay:
    day: date
    name: str  # "Saturday"
    short: str  # "Dec 12"
    today: bool
    slots: tuple[WeekSlot, ...]
    visits: tuple[str, ...]


def _runs_on(medicine, day: date) -> bool:
    """A medicine with a last day is not shown after it; one without runs every day."""
    if not medicine.end_date:
        return True
    try:
        return date.fromisoformat(medicine.end_date) >= day
    except ValueError:
        return True  # an unreadable date is shown rather than hidden


def reminder_medicine_text(medicine) -> str:
    name = medicine_title(medicine.name, medicine.dose)
    instruction = medicine.instruction_quote
    if not instruction and re.search(
        r"\bwith (?:food|meals|water)\b|\bwhile\b", medicine.how_often, re.I
    ):
        instruction = medicine.how_often
    return f"{name} — {instruction}" if instruction else name


def week_days(schedule, today: date, count: int = 7) -> list[WeekDay]:
    """The next `count` days from the schedule code built: each time of day with the
    medicines due then, and any visit on that date. Nothing is worked out here but which
    days a course with a last day still runs."""
    days = []
    for offset in range(count):
        day = today + timedelta(days=offset)
        slots = []
        for dose in sorted(schedule.daily, key=lambda d: d.time):
            names = tuple(reminder_medicine_text(m) for m in dose.medicines if _runs_on(m, day))
            if names:
                slots.append(WeekSlot(dose.label, clock_label(dose.time), names))
        visits = tuple(
            v.what + (f", {clock_label(v.time)}" if v.time else "")
            for v in schedule.follow_ups
            if v.date == day.isoformat()
        )
        days.append(
            WeekDay(
                day=day,
                name=f"{day:%A}",
                short=f"{day:%b} {day.day}",
                today=offset == 0,
                slots=tuple(slots),
                visits=visits,
            )
        )
    return days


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
    if line.review_note or line.kind == "no_date":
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
        return [("Strength", dose or MISSING_FACT, not dose), ("How often", no_schedule, False)]
    return [
        ("Strength", dose or MISSING_FACT, not dose),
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
    "diet_limits": "Your papers list these care instructions. Check each one against them.",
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
# The patient's own changes (ADR-0075): used everywhere, shown calmly next to the papers' words.
YOUR_CHANGES_TITLE = "Your changes"
YOUR_CHANGES_LEAD = (
    "AfterCare uses what you entered. Your papers' own words are shown next to each change."
)
RECOMMENDATIONS_EMPTY = "Your papers do not list any food or drink limits."
# The diet agent (ADR-0073): its own section on Recommendations, below the papers' own limits.
DIET_GUIDANCE_TITLE = "Dietary choices"
DIET_GUIDANCE_LEAD = (
    "The diet agent finds why you were in hospital in your papers, reads official diet advice "
    "for it (NIH and MedlinePlus), and checks it against your limits, allergies and medicines. "
    "Every line links to its source."
)
DIET_SHOW_BUTTON = "Show my dietary choices"
DIET_AGAIN_BUTTON = "Ask again"
DIET_WORKING = "The diet agent is reading your papers and official advice for your condition…"
DIET_UNAVAILABLE = (
    "The diet agent could not answer just now. Please try again in a minute. Your papers' own "
    "food and drink limits are above."
)
DIET_ASK_BUTTON = "Ask a follow-up in Ask"
DIET_QUESTION = "What foods should I include in my diet?"
# The fixed questions an Ask link may send (no text from the address is ever sent).
ASK_TOPICS = {"diet": DIET_QUESTION}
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


# --- a course's first day at home gives its last day (ADR-0078) ---

FIRST_DAY_LABEL = "First dose at home"


def first_day_question(days: int) -> str:
    noun = "day" if days == 1 else "days"
    return (
        f"Your papers say this course lasts {days} {noun}. When did you take (or will you take) "
        "your first dose at home? AfterCare works out the last day for you."
    )


def course_last_day(first: str | None, days: int) -> date | None:
    """The last day of a course from its first day: first + days − 1. None for an unreadable
    first day. Code does this sum; nothing else is guessed."""
    try:
        start = date.fromisoformat((first or "").strip())
    except ValueError:
        return None
    return start + timedelta(days=days - 1)


def last_day_sentence(last: date) -> str:
    return (
        f"Your last dose would be {last:%A}, {last:%B} {last.day}, {last.year}. "
        "Press Looks right to keep it."
    )


# --- quick setup (ADR-0077): only what needs a look, then one confirmation ---

QUICK_TITLE = "Check what we found"
QUICK_ALL_BUTTON = "Review everything one by one"
QUICK_READY_ONLY = "Everything matches your papers word for word."
QUICK_REVIEW_LEAD = "Here is what you decided. Confirm to start using AfterCare."


def needs_a_look(item) -> bool:
    """An item the patient should see before it is kept: its words were not found in the PDF,
    a medicine lacks its dose or how often, or a course has a length but no last day. Allergies,
    warning signs and notes are always read (ADR-0056), so they are shown too."""
    if item.section in READ_AND_UNDERSTAND_SECTIONS:
        return True
    if item.quote_status == "not_found":
        return True
    if item.section == "medicines":
        data = item.data
        # A stopped or paused medicine has nothing to take, so no dose or schedule is missing.
        active = data.get("status") not in ("STOPPED", "PAUSED")
        if active and (not data.get("dose") or not data.get("frequency")):
            return True
        if item.course == "needs_last_day":
            return True
    return False


def quick_setup_lead(total: int, to_check: int) -> str:
    """ "We found 14 items. 11 match your papers word for word. 3 need a quick look." """
    ready = total - to_check
    found = f"We found {total} item{'s' if total != 1 else ''} in your papers."
    if not to_check:
        return f"{found} {QUICK_READY_ONLY}"
    matched = (
        "1 matches your papers word for word and is ready."
        if ready == 1
        else f"{ready} match your papers word for word and are ready."
    )
    look = "1 needs a quick look." if to_check == 1 else f"{to_check} need a quick look."
    return f"{found} {matched} {look}"


def quick_kept_note(count: int) -> str:
    """Said on the last step: what Confirm keeps without a separate look."""
    noun = "item that matches" if count == 1 else "items that match"
    return f"Confirm also keeps the {count} {noun} your papers word for word."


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


# The Summary, folded into the Ask home (ADR-0077): the papers at a glance, details one click away.
GLANCE_TITLE = "Your papers at a glance"
GLANCE_DETAILS = "See every detail"


def glance_heading(medicine_count: int, changed_count: int) -> str:
    """ "Your papers at a glance · 8 medicines · 3 changed" """
    parts = [GLANCE_TITLE, f"{medicine_count} medicine{'s' if medicine_count != 1 else ''}"]
    if changed_count:
        parts.append(f"{changed_count} changed")
    return " · ".join(parts)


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
    "What do I take today?",
    "What is each of my medicines for?",
    "Which medicine is new?",
    "When is my next visit?",
)
ANSWER_TAG = re.compile(r"\[([DLTSGW]\d+)\]")
_BOLD = re.compile(r"\*\*(.+?)\*\*")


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


def answer_html(
    text: str,
    labels: dict[str, str],
    kinds: dict[str, str] | None = None,
    urls: dict[str, str] | None = None,
) -> str:
    """The answer as safe HTML: everything is escaped first, then **bold** and [D1] tags are made.

    Paragraphs (split at blank lines) become <p>; runs of "- " lines become one list, so a
    medicine-by-medicine answer reads as rows; the edited-details note gets its own box.
    A tag with no known label is dropped, so a patient never sees a bare code like [D7].
    A source from the patient's papers is a highlighter tag the page can open (data-cite holds
    only the ID, which ANSWER_TAG limits to a letter and digits); a drug-label source is an
    outlined tag, so it never looks like the patient's own papers (ADR-0048).
    """
    safe = _BOLD.sub(r"<b>\1</b>", escape(text))

    def tag(match: re.Match) -> str:
        source_id = match.group(1)
        label = labels.get(source_id)
        if not label:
            return ""
        kind = (kinds or {}).get(source_id)
        url = (urls or {}).get(source_id) or ""
        if kind == "web" and url.startswith("https://"):
            # An official health page: the tag is its link, opened in a new tab.
            return (
                f'<a class="ac-cite-label" href="{escape(url, quote=True)}" target="_blank" '
                f'rel="noopener noreferrer">{escape(label)} ↗</a>'
            )
        if kind is not None and kind != "paper":
            # A drug label, a term definition, the patient's own schedule or general diet
            # guidance never looks like the patient's papers (ADR-0048, ADR-0073, ADR-0076).
            return f'<span class="ac-cite-label">{escape(label)}</span>'
        return (
            f'<span class="ac-cite" role="button" tabindex="0" data-cite="{source_id}">'
            f"{escape(label)}</span>"
        )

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


def diet_answer_html(
    text: str,
    labels: dict[str, str],
    kinds: dict[str, str] | None = None,
    urls: dict[str, str] | None = None,
) -> str:
    """The diet agent's answer as a green box: one bullet per suggestion with small numbered
    markers, and the sources once each in a numbered list at the bottom (official pages stay
    live links). Every word is escaped first; a tag with no known label is dropped."""
    numbers: dict[str, int] = {}

    def marks(line: str) -> str:
        found = []
        for source_id in ANSWER_TAG.findall(line):
            if labels.get(source_id) and source_id not in found:
                found.append(source_id)
                numbers.setdefault(source_id, len(numbers) + 1)
        return "".join(f'<sup class="ac-diet-mark">{numbers[s]}</sup>' for s in found)

    def words(line: str) -> str:
        bare = ANSWER_TAG.sub("", line).strip().removeprefix("- ").strip()
        return _BOLD.sub(r"<b>\1</b>", escape(bare))

    lead: list[str] = []
    items: list[str] = []
    notes: list[str] = []
    for line in (raw.strip() for raw in text.split("\n")):
        if not line:
            continue
        if not ANSWER_TAG.search(line):
            notes.append(f"<p>{words(line)}</p>")  # the code-written limits line and note
        elif line.startswith("Your papers list") and not items:
            # The condition the papers name heads the box; every other line is a pointer.
            lead.append(f'<p class="ac-diet-lead">{words(line)}{marks(line)}</p>')
        else:
            items.append(f"<li>{words(line)}{marks(line)}</li>")
    sources = []
    for source_id, number in numbers.items():
        label = escape(labels[source_id])
        url = (urls or {}).get(source_id) or ""
        if (kinds or {}).get(source_id) == "web" and url.startswith("https://"):
            label = (
                f'<a href="{escape(url, quote=True)}" target="_blank" '
                f'rel="noopener noreferrer">{label} ↗</a>'
            )
        sources.append(f'<li><span class="ac-diet-num">{number}</span>{label}</li>')
    parts = ['<div class="ac-diet-box">', *lead]
    if items:
        parts.append('<ul class="ac-diet-list">' + "".join(items) + "</ul>")
    parts += [f'<div class="ac-diet-notes">{"".join(notes)}</div>'] if notes else []
    if sources:
        parts.append(
            '<div class="ac-diet-sources"><p>Sources</p><ol>' + "".join(sources) + "</ol></div>"
        )
    return "".join([*parts, "</div>"])


def _list_html(items: list[str]) -> str:
    return '<ul class="ac-answer-list">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


# --- the new Ask workspace and its rail (ADR-0068) ---------------------------------------------

ASK_PLACEHOLDER = "Ask about your papers, medicines or visits"
ASK_EMPTY_LEAD = (
    "Ask in your own words. Answers come from the papers you confirmed, and you can see "
    "the lines they used."
)
ASK_WAITING_SHORT = "Safety check first, then the planner hands your question to the right agent…"
# Shown under an answer: the steps that answered it (the backend writes them).
AGENT_TRAIL_LABEL = "How this was answered"


def agent_trail_text(steps: list[str]) -> str:
    """ "Safety check → Planner → Medication agent", or "" when there is nothing to show."""
    return " → ".join(steps)


READ_ALOUD = "Read aloud"
GAP_CHIP = "Not answered from your papers"
GAP_HINT = (
    "Try asking about one medicine by name, or look through your Summary and Schedule. "
    "Your pharmacist or care team can answer anything your papers don't cover."
)
NEW_PAPERS_PENDING = "You uploaded new papers. Check them so AfterCare uses the latest version."
SCHEDULE_TODAY_TITLE = "Your schedule for today"
SCHEDULE_TODAY_NOTE = "From your Schedule page, built from the papers you confirmed."
# Replies not answered from the papers get the "not in your papers" frame, never a dead end.
GAP_OUTCOMES = ("fallback", "out_of_scope", "conflict")
_TIME_QUESTION = re.compile(
    r"\b(take|due|have)\b.*\b(today|now|tonight|this (morning|afternoon|evening)|"
    r"at \d{1,2}(:\d{2})?\s*(am|pm)?|morning|evening|bedtime)\b",
    re.IGNORECASE,
)


def ask_greeting(display_name: str) -> str:
    first = display_name.strip().split(" ")[0] if display_name.strip() else ""
    return f"Hi {first}, what would you like to know?" if first else "What would you like to know?"


def papers_chip_text(confirmed_at: str | None) -> str:
    """ "Using the papers you confirmed · Dec 1" (or without the day if it is unknown)."""
    try:
        day = datetime.fromisoformat(confirmed_at.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return "Using the papers you confirmed"
    return f"Using the papers you confirmed · {day.strftime('%b')} {day.day}"


def reply_kind(outcome: str, tier: int) -> str:
    """How a reply is framed: "emergency", "gap" (not answered from the papers), "care_team" or
    "answer". The backend decides every word; only the card around them changes."""
    if outcome == "emergency":
        return "emergency"
    if outcome in GAP_OUTCOMES:
        return "gap"
    if tier == 2:
        return "care_team"
    return "answer"


def asks_what_to_take_when(question: str) -> bool:
    """ "What do I take at 6pm?", "what's due tonight": a question the Schedule page answers."""
    return bool(_TIME_QUESTION.search(question))


def spoken_text(text: str) -> str:
    """The answer as plain words for the browser's read-aloud voice: no tags, no bold marks."""
    plain = ANSWER_TAG.sub("", _BOLD.sub(r"\1", text))
    return re.sub(r"\s+", " ", plain).strip()


def source_title(page: int | None) -> str:
    return f"From your papers, page {page}" if page else "From your papers"


def citation_urls(citations: list) -> dict[str, str]:
    """Source ID -> link, for official health pages only."""
    return {c.id: c.url for c in citations if getattr(c, "url", None)}


def citation_kinds(citations: list) -> dict[str, str]:
    """Source ID -> "paper" or "label": a drug-label tag must never look like the papers."""
    return {citation.id: citation.kind for citation in citations}


# --- the Today rail -----------------------------------------------------------------------------

TODAY_NO_TIMES = "No daily reminder times yet. Choose them on your Schedule page."
TODAY_NO_PROFILE = "Check your newest papers to mark doses here."
MARK_TAKEN = "Mark taken"
SAVE_TAKEN = "Save"
CANCEL = "Cancel"
UNDO = "Undo"
DOSE_FAILED = "That didn't save. Please try again."
NEXT_VISIT_TITLE = "Next visit"
LAST_VISIT_TITLE = "Last listed visit"
NO_VISIT = "No visits are listed in your papers."
VISIT_PASSED = "This date has passed. Call your care team if you still need this visit."
CALL_911_TITLE = "Call 911 if"
CARE_TEAM_TITLE = "Your care team"
SEE_SCHEDULE = "See your schedule"
SEE_SUMMARY = "See all of them in your Summary"
PREPARE_VISIT = "Prepare for this visit"
BACK_TO_TODAY = "Back to Today"
PAGE_NOTE = "Highlighted lines are the ones this answer used. The darker one is the tag you picked."
_CALL_911_PREFIX = "Your papers say to call 911 for: "
_CONTACT_LINE = re.compile(r"^(?P<name>.+?): (?P<phone>.+?)(?: \((?P<hours>.+)\))?\.?$")
TIMELINE_START, TIMELINE_END = 6, 24  # the rail's day runs from 6 AM to midnight


def confirm_dose_text(name: str) -> str:
    return f"Save {name} as taken now?"


def taken_word(status: str | None, clock: str) -> str:
    return f"Missed, {clock}" if status == "MISSED" else f"Taken {clock}"


def to_local(iso_moment: str, offset_minutes: int) -> datetime:
    """A moment in the browser's own time, as a plain datetime. `offset_minutes` is what the
    browser's Date.getTimezoneOffset() returns: minutes behind UTC (300 in New York in winter).
    A moment without a time zone is taken to be UTC, as the backend stores it."""
    moment = datetime.fromisoformat(iso_moment.replace("Z", "+00:00"))
    if moment.tzinfo is not None:
        moment = moment.astimezone(UTC).replace(tzinfo=None)
    return moment - timedelta(minutes=offset_minutes)


def local_clock(iso_moment: str, offset_minutes: int) -> str:
    moment = to_local(iso_moment, offset_minutes)
    return clock_label(f"{moment.hour:02d}:{moment.minute:02d}")


def local_day_and_time(iso_moment: str, offset_minutes: int) -> str:
    """ "Dec 9, 2026 at 4:07 PM", in the browser's own time (never UTC)."""
    moment = to_local(iso_moment, offset_minutes)
    clock = clock_label(f"{moment.hour:02d}:{moment.minute:02d}")
    return f"{moment.strftime('%b')} {moment.day}, {moment.year} at {clock}"


def dose_marks(daily: Sequence, doses: Sequence, today: date, offset_minutes: int) -> dict:
    """(slot index, medicine item ID) -> the dose report that covers it today.

    A medicine taken twice a day sits in two slots; today's reports for it fill its slots in time
    order. Code only: nothing here judges whether a dose was right."""
    marks: dict[tuple[int, str], object] = {}
    item_ids = {line.item_id for slot in daily for line in slot.medicines if line.item_id}
    for item_id in sorted(item_ids):
        slots = [
            index
            for index, slot in enumerate(daily)
            for line in slot.medicines
            if line.item_id == item_id
        ]
        reports = sorted(
            (
                entry
                for entry in doses
                if entry.medicine_item_id == item_id
                and to_local(entry.occurred_at, offset_minutes).date() == today
            ),
            key=lambda entry: entry.occurred_at,
        )
        for index, entry in zip(slots, reports, strict=False):
            marks[(index, item_id)] = entry
    return marks


def timeline_share(hhmm: str) -> float | None:
    """Where a time sits on the rail's 6 AM to midnight line, from 0 to 1; None if outside it."""
    try:
        hour, minute = (int(part) for part in hhmm.split(":"))
    except ValueError:
        return None
    hours = hour + minute / 60
    if not TIMELINE_START <= hours <= TIMELINE_END:
        return None
    return (hours - TIMELINE_START) / (TIMELINE_END - TIMELINE_START)


def next_visit(follow_ups: Sequence, today: date) -> tuple[object | None, bool]:
    """(visit, has its date passed?) for the rail. The next visit dated today or later (the
    patient's date, else the papers'); else the first with no date; else the latest, marked as
    passed, so the rail never says "no visits" when the papers list one."""
    upcoming, undated, passed = [], [], []
    for line in follow_ups:
        chosen_or_papers = line.date or getattr(line, "papers_date", None)
        try:
            day = date.fromisoformat(chosen_or_papers) if chosen_or_papers else None
        except ValueError:
            day = None
        if day is None:
            undated.append(line)
        elif day >= today:
            upcoming.append((day, line))
        else:
            passed.append((day, line))
    if upcoming:
        return min(upcoming, key=lambda pair: pair[0])[1], False
    if undated:
        return undated[0], False
    if passed:
        return max(passed, key=lambda pair: pair[0])[1], True
    return None, False


def date_tile(iso_day: str | None) -> tuple[str, str] | None:
    """("DEC", "15") for a visit's date tile, or None when the date is unknown."""
    try:
        day = date.fromisoformat(iso_day) if iso_day else None
    except ValueError:
        return None
    return (day.strftime("%b").upper(), str(day.day)) if day else None


def warning_lines(summary) -> list[str]:
    """The papers' own call-911 signs, without the sentence around them."""
    lines = []
    for section in summary.sections:
        if section.key != "call_911":
            continue
        for line in section.lines:
            text = line.text.removeprefix(_CALL_911_PREFIX).rstrip(".").strip()
            if text:
                lines.append(text[:1].upper() + text[1:])
    return lines


@dataclass(frozen=True)
class Contact:
    name: str
    phone: str
    hours: str | None


def care_team_contacts(summary) -> list[Contact]:
    """The care team, read back from the Summary's "Who to call" lines ("Name: phone (hours).")."""
    contacts = []
    for section in summary.sections:
        if section.key != "care_team":
            continue
        for line in section.lines:
            match = _CONTACT_LINE.match(line.text.strip())
            if match:
                contacts.append(Contact(match["name"], match["phone"], match["hours"]))
    return contacts


def tel_href(phone: str) -> str | None:
    """A tap-to-call link, or None when the text holds too few digits to be a number."""
    digits = re.sub(r"[^\d+]", "", phone.split(" or ")[0])
    return f"tel:{digits}" if sum(char.isdigit() for char in digits) >= 3 else None


# --- setup, before the papers are confirmed -----------------------------------------------------

SETUP_LEAD = "Three steps, then you can ask anything about your papers."
SETUP_STEPS = ("Upload your papers", "Check what we found", "Ask anything")
SETUP_UPLOAD_TEXT = (
    "Add the PDF you were given when you left the hospital. AfterCare reads every page."
)
SETUP_CHECK_TEXT = (
    "Look at each one and confirm, fix or remove it. AfterCare only uses what you confirm."
)
_FOUND_WORDS = (
    ("medicines", "medicine", "medicines"),
    ("warning_signs", "warning sign", "warning signs"),
    ("care_team", "phone number", "phone numbers"),
    ("follow_ups", "visit", "visits"),
)


def setup_stage(has_summary: bool, draft_status: str | None) -> int:
    """0 = upload, 1 = check, 2 = ready to ask."""
    if has_summary:
        return 2
    return 1 if draft_status else 0


def found_sentence(items: Sequence) -> str:
    """ "We found 7 medicines, 4 warning signs and 1 visit in your papers." """
    counts = Counter(item.section for item in items)
    parts = [
        f"{counts[key]} {one if counts[key] == 1 else many}"
        for key, one, many in _FOUND_WORDS
        if counts[key]
    ]
    if not parts:
        return "We read your papers."
    listed = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return f"We found {listed} in your papers."


# --- the Summary's "what changed" card (tester feedback, docs/assignment/user-sessions.md) ---

WHAT_CHANGED_TITLE = "What changed in your medicines"
WHAT_CHANGED_NONE = "Your papers don't mark any medicine as new, changed, stopped or paused."
_CHANGE_ORDER = ("NEW", "CHANGED", "STOPPED", "PAUSED")


def what_changed(medicines: Sequence) -> list[tuple[str, str, str | None]]:
    """(medicine, status, the papers' change note) for every medicine the papers mark as new,
    changed, stopped or paused, in that order. Only the papers' own status and note are used."""
    rows = [m for m in medicines if m.status in _CHANGE_ORDER]
    rows.sort(key=lambda m: _CHANGE_ORDER.index(m.status))
    return [(m.name, m.status, m.note) for m in rows]


# --- times shown in the browser's own time zone (testers saw UTC on Visit prep) ---

# Runs in the browser: rewrites every <time data-local> into the person's local date and time.
LOCALIZE_TIMES_JS = (
    "document.querySelectorAll('time[data-local]').forEach((t) => { "
    "const d = new Date(t.dateTime); if (isNaN(d)) { return; } "
    "t.textContent = d.toLocaleString(undefined, {month: 'short', day: 'numeric', "
    "year: 'numeric', hour: 'numeric', minute: '2-digit'}); t.removeAttribute('data-local'); })"
)


def local_time_html(iso_moment: str, *, seconds: bool = False) -> str:
    """A <time> element the browser turns into local time. Until then (or without JavaScript) it
    reads as UTC and says so. Everything in it is escaped."""
    try:
        moment = datetime.fromisoformat(iso_moment.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return escape(str(iso_moment))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    moment = moment.astimezone(UTC)
    clock = moment.strftime("%I:%M:%S %p" if seconds else "%I:%M %p").lstrip("0")
    fallback = f"{moment.strftime('%b')} {moment.day}, {moment.year} at {clock} UTC"
    stamp = escape(moment.isoformat(), quote=True)
    return f'<time data-local datetime="{stamp}">{escape(fallback)}</time>'
