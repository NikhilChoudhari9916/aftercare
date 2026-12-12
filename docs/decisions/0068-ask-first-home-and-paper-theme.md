# ADR-0068: Ask as the home screen, a Today rail, the page beside the answer, and a light "paper" look

- **Status:** Accepted (directed by Nikhil 2026-12-11; teammates to review before merging)
- **Date:** 2026-12-11
- **Deciders:** Nikhil (user-directed), built with Claude; Vinaya and Tirth to review
- **Supersedes:** the look in ADR-0039 (its rules still hold: WCAG AA contrast, 48 px tap targets, reduced motion, words with every color, no outside fonts or scripts, no new dependencies)

## Context

Testers and the team found the app hard to use day to day (`docs/assignment/user-sessions.md`):
- Ask was one page among nine.
- "What do I take at 6pm?" ended without an answer.
- No tester found how to log a dose.
- Report times were shown in UTC.
- "What changed" was hard to find on Summary.
- The dark "midnight glass" theme made long medical text tiring.

Nikhil approved a mockup on claude.ai, now saved in `docs/ui-mockup/`.

## Decision

Rebuild the NiceGUI screens to that mockup, in the same two-process app. The backend is unchanged.

- **Ask is home.** Once the papers are confirmed, `/` (and `/ask`) is a conversation. Beside it is a rail.
  - **Today:** the day's doses on a 6 AM–midnight timeline, the next visit with a date tile (a passed visit is labelled as passed, never "no visits"), the papers' own call-911 signs and the care team with a tap-to-call link.
  - **The page an answer used:** after a source tag is picked, the rail shows the cited lines, with the picked one highlighted.

  Before confirmation, `/` shows three numbered setup steps with what was found ("7 medicines, 4 warning signs…").
- **Four reply frames, chosen by code from `outcome` and `tier`.** The backend still decides every word.
  - Emergency: the fixed 911 text on red, with a Call 911 button.
  - Care team: an amber chip and a tap-to-call button.
  - Not answered from your papers: amber, with a next step (Summary, Schedule, the pharmacist or care team), so it is never a dead end.
  - Answer: a white card.

  A question about what to take at a time of day also gets today's schedule, built by code from the confirmed papers and the chosen times.
- **Citations:**
  - A tag from the papers is a highlighter pill that opens its lines.
  - A drug-label tag is an outlined tag, so it never looks like the patient's papers (ADR-0048).
  - Both are made only after the whole answer is escaped.
- **Logging a dose from the rail keeps the two steps of ADR-0029/0031.** "Mark taken" runs the existing preview, which passes the safety gate; the dose is saved only after "Save". Undo deletes the report.
- **Times:** shown in the browser's own time zone on the rail and on Visit prep.
- **Navigation:**
  - The top bar has Ask, Summary, Schedule, Recommendations, Visit prep and People.
  - Upload and Review are in the account menu.
  - An aide's home shows only their invitations and the schedules they may see, with no links to owner-only pages.
- **Schedule:** a day strip, one column per part of the day; a "Not every day" list; visit cards with date tiles; the calendar download. The reminder-time questions of ADR-0057 stay below the strip.
- **Summary** opens with "What changed in your medicines", taken from the papers' own statuses and notes.
- **The look ("paper"):**
  - a warm off-white page, white cards with thin borders, ink-black primary buttons;
  - one green accent, highlighter yellow for the patient's own papers, red only for emergencies, amber for "not in your papers";
  - Inter served from our own server (the mockup's Geist would need a third party) and the system monospace.
- **Lessons from the review of #81–#92, built in:**
  - Review-screen checks accept real clinical notation, doses and phone formats.
  - The date picker cannot clear a chosen day.
  - Every button style is at least 48 px and listed in `tests/ui/test_theme.py`.
  - The UI reuses one backend connection per event loop and stores no cookies in it.

## Where the mockup was not followed, and why

- **The papers' line on the review card:** ADR-0056 removed it, and that decision stands.
- **A drug-label sentence inside a papers answer:** answers are written by the backend under ADR-0046/0059; the UI only frames them.
- **Whole pages with page turns:** the backend returns only the cited passages, so the rail shows those, grouped by page. Whole pages would need a new owner-only endpoint.
- **One-tap "Mark taken":** it stays two taps (Mark taken, then Save), to keep the separate confirmation of ADR-0029/0031.
- **"Food and drink":** the nav keeps "Recommendations", the page name of ADR-0056.
- **Phone-width layout:** not tuned (owner decision, 2026-11-26). Layouts wrap, but no phone pass was done.

## Consequences

- One screen does the daily work. Other pages are a click away.
- No backend, prompt, safety rule or validator changed. Tier 1 still shows only the fixed words, and the gate still runs before every answer and before every dose report.
- `ui/` changed, so the Assignment 5 baseline gets a new revision.
- The UI must still be tried by external users. The four tester findings above should be retested.
