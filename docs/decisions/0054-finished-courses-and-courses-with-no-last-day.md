# ADR-0054: A course whose last day has passed is shown as finished, and a length with no last day is never guessed

- **Status:** Accepted by the project owner's request, 2026-11-29. Teammate review is still needed. Superseded in part by ADR-0078: the patient's first day at home now gives the last day.
- **Date:** 2026-11-29
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It adds to ADR-0042 (the schedule and calendar) and ADR-0046 (the papers' words
  are shown as written).

## Context

Only the calendar file knew today's date. It skipped a course whose last day had passed, and nothing
else did. So a paper that said "azithromycin, 3 more days, last dose Nov 21" still showed the medicine
in the daily schedule and on the Summary after Nov 21, with no sign the course was over. The
confirmation card showed "4 more days" and "Last day: 2026-11-22" side by side with no link between
them.

A second gap: the extraction fills the last day only when the papers write a date. A paper that says
only "take for 3 days" gave no last day, and the calendar then made **30 days** of reminders for an
antibiotic.

## Decision

Plain code (`app/summary/courses.py`), no model. "Today" is always passed in.

- **Finished.** A medicine that is not stopped or paused, whose last day is before today, is
  **finished**. It leaves the daily schedule, gets no calendar events, and is listed under "Finished"
  with "Ended on <date>". The Summary card and its sentence say the last day has passed. The last day
  itself still counts as a day to take it.
- **A length with no last day.** A scheduled (not "as needed") medicine whose words give a length
  ("for 3 days", "4 more days", "for the next 2 weeks", "a 5-day course", "x 10 days") but that has no
  valid last day is listed as **needs a last day**, with no doses and no calendar events. A "30 day
  supply" is not a length. **No date is worked out from the length**, because the start point is not
  always written. The patient adds the last day on the confirmation step; once it is there, the
  medicine joins the schedule.
- **Confirmation card.** A medicine in either state shows a notice on its card. The notice for a
  missing last day disappears as soon as the patient types a last day under "Fix it".
- **Where it applies.** The confirmation screen, the Summary, the Schedule, the calendar file and the
  schedule tool the question agent can read.
- The papers' own words ("4 more days") are still shown unchanged (ADR-0046).

## Alternatives considered

- **Work out the last day** from the length and the discharge date. Rejected: "for 3 days" can start
  at discharge, the next dose, or the pharmacy fill, and a wrong calendar is worse than a missing one.
- **Block confirming until a last day is entered.** Rejected: the patient may not know it, and a hard
  stop on a screen they can only skip by guessing would push them to guess.
- **Delete a finished medicine from the profile.** Rejected: the papers listed it, and the patient
  should see that it ended rather than have it disappear.

## Consequences

- **Not changed: Ask.** Ask shows only original excerpts and fixed responses (ADR-0046, ADR-0047), so a
  list answer still reads the table as written and does not say a course has ended. A fixed "this
  course has ended" line there is a follow-up that needs the same review.
- The length words are matched with a short list of phrasings. An unusual phrasing ("for a week",
  "until the bottle is empty") is not caught, and such a medicine is treated as having no length.
- "Today" is the computer's local date, the same as the calendar already used.
- A medicine the extraction gave a wrong last day, or one the patient typed wrongly, is trusted as
  written. The confirmation screen shows the date for the patient to check.
- The extraction prompt, schema, safety gate and validators are unchanged.
