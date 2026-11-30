# ADR-0049: Two new medicine statuses, PAUSED and NOT_STATED

- **Status:** Accepted by the project owner's request, 2026-11-29. Teammate review is still needed.
- **Date:** 2026-11-29
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It amends ADR-0040 (the schedule): a PAUSED medicine is treated like a
  STOPPED one, with no time and no calendar event.

## Context

A medicine had to be one of five statuses: NEW, CHANGED, STOPPED, CONTINUED or AS_NEEDED. Two
real discharge papers do not fit.

1. **The paper gives no status.** Many papers list the medicines with no New or Changed label.
   The extraction schema has no "not stated" value, so the model must pick one, and in our
   earlier test with no labels it picked CONTINUED. A guess then looks like the paper's own
   words, and the Summary says "Your papers say to continue".
2. **The paper pauses a medicine.** "HOLD until seen by PCP" means do not take it for now, but it
   may start again. The only fitting status was STOPPED, which means finished. A patient may
   throw the bottle away, or never ask about starting it again.

Both came from the synthetic Patient 3 and Patient 4 PDFs added in #37.

## Decision

- Add **`PAUSED`**: the papers say to hold the medicine for now, or until something happens.
- Add **`NOT_STATED`**: the papers do not say whether the medicine is new, changed or unchanged.

**How PAUSED behaves**
- The card says "Paused" and "On hold: [the papers' own words]", followed by "Ask your care team
  or your pharmacist before you start it again." With no words in the papers it says "Your
  papers say to pause this medicine."
- The app never says when to restart. That stays a question for the care team.
- No reminders and no calendar events. The Schedule page lists it under "Paused", the plan
  refuses reminder times for it, and the card has no how-to line and no "Ask what it's for"
  button. The papers' words are kept in `change_note`, so nothing in the schema changes shape.
- "Paused" wins over "only when needed", the same way "Stopped" does.

**How NOT_STATED behaves**
- The card shows "Not stated" and does not call the medicine new, changed or unchanged.
- It is treated as a medicine in use, scheduled when the timing is clear. It is on the
  discharge list and the papers say nothing about holding or stopping it.
- On the confirmation screen the Status list offers every status, so the patient can pick one
  if they know it.

**The extraction prompt.** `extraction_system_prompt_v2.txt` differs from v1 in one line, the
status rule: PAUSED for a hold, NEW, CHANGED or CONTINUED only when the paper says so about
that medicine (in a table label or a sentence), NOT_STATED otherwise, and never from the order
of the list or general knowledge. **(Update 2026-11-29: v3, which includes this rule, became the
default; see ADR-0050.)** A new setting,
`EXTRACTION_PROMPT_VERSION`, selects the file. v2 becomes the default only after
`python -m tests.eval.extraction_eval` has run on the real model and shows no regression on
Patient 1. Until then the model never produces the two new statuses; the patient can still set
them by hand.

The extraction answer keys now expect NOT_STATED for an unlabelled medicine and PAUSED for the
held lisinopril.

## Alternatives considered

- **Keep guessing a status.** A guess reads as the paper's own words. Rejected.
- **Show a held medicine as STOPPED (what happened before).** It means finished, so the patient
  may discard it or never ask about it. Rejected.
- **Call it HELD.** The owner chose PAUSED.
- **A separate "paused until" field.** The papers' own words in `change_note` carry the same
  information without a schema change. Not now.
- **Make v2 the default now.** The real-model run is not done. Rejected until it is.

## Consequences

- Stored profiles are unaffected: a status is a string in the saved item.
- Anywhere that treats STOPPED specially now treats PAUSED the same way: the schedule, the plan,
  the calendar, the Summary and the Ask button. A future status must be handled in those places
  too.
- The answer prompts (v7, v8, v11) still list the old five statuses and are not changed. Under
  ADR-0046 Ask shows original excerpts, and the profile text given to the model prints PAUSED
  and NOT STATED as words.
- **Risk:** the model may label something PAUSED that is not, so no reminder is made for a
  medicine the patient should take. The patient sees the "Paused" chip and the papers' words next
  to the original line on the confirmation screen. This is a reason to run the real-model check
  before v2 is the default.
- CLAUDE.md sections 2 and 9 are updated to list the two statuses.
