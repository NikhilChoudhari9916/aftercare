# ADR-0077: Quick setup, and the Summary folded into the Ask home

- **Status:** Accepted by the project owner's instruction, 2026-12-12 (team review pending)
- **Date:** 2026-12-12
- **Deciders:** Nikhil (owner), built with Claude
- **Supersedes:** in part ADR-0052 (every item is a step) and the Summary's place in the top menu
  (ADR-0068)

## Context

Testing the hosted demo, the owner found the setup too long: upload, check every medicine and
detail one at a time, read the Summary, then set reminder times. He found the Summary page
useless as a separate step and asked for minimal setup. The PDF's text is exact, but which line
is a medicine, its dose, how often and its status are the extraction model's reading. Most items'
words are found word for word in the PDF, though, and have nothing missing.

## Decision

1. **Quick setup.** The confirmation screen opens with one line, for example "We found 11 items
   in your papers. 9 match your papers word for word and are ready. 2 need a quick look." Only
   the items that need a look get a step:
   - the item's words were not found in the PDF;
   - a medicine that is not stopped or paused lacks its dose or how often;
   - a course has a length but no last day;
   - allergies, warning signs and special notes, which the patient always reads (ADR-0056).

   The final Confirm says it also keeps the matching items, and keeps them exactly as read.
   "Review everything one by one" opens the old flow.
2. **Nothing unconfirmed is used** still holds. The backend still receives an explicit decision
   for every item, made by the patient's Confirm.
3. **The Summary in the Ask home.** Ask's welcome area has a collapsed "Your papers at a glance"
   panel: each medicine with its dose, how often and status, what changed, and "See every
   detail". Summary leaves the top menu, but its page stays in the account menu. After confirming,
   the next steps are "Set up your reminders" and "Go to Ask".

## Consequences

- Setup for the synthetic Patient 1 papers goes from 11 steps to 1.
- A matching item is kept without the patient looking at it on its own. Its words were found
  in the PDF and nothing is missing, and the patient can still edit it later or review
  everything.
- UI only; no backend, model or safety change. Checked in a local browser with the demo backend:
  quick setup, Confirm, and the Ask home panel.
