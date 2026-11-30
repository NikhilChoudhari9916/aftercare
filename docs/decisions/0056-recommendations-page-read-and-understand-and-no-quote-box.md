# ADR-0056: A Recommendations page, "I have read and understand", and no quote box on the confirmation card

- **Status:** Accepted by the project owner's request, 2026-11-30. Teammate review is still needed.
- **Date:** 2026-11-30
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It changes one display rule in `CLAUDE.md` section 2 ("shown next to the
  original line from the papers") and adds a page. Ask, the extraction and what is stored are
  unchanged.

## Context

Three things on the patient's screens did not fit what they are for:

1. **Food and drink limits** were checked once on the confirmation screen and then sat among the
   other cards on the Summary. They are advice the patient comes back to, not a one-time check.
2. **Warning signs, allergies and special notes** asked the patient to say they "match my papers" or
   "look right". The patient cannot confirm a warning sign is medically correct. What the app can
   honestly ask is that they have read it.
3. **The "From your papers" quote box** on every confirmation card repeated the model's copy of a line.
   On a table row that wraps over two lines the model's copy stopped mid-sentence ("Use acetaminophen
   if you"), which looked broken and weakened the point of showing the original words.

## Decision

- **A "Recommendations" page** in the menu (patient and aide), after Schedule. It shows the confirmed
  food and drink limits in the papers' own words, each with "From your papers, page N", and says
  plainly when the papers list none. It reads what the Summary already returns, so nothing in the
  backend changed. The limits leave the Summary, which links to the new page. Nothing outside the
  papers is added (ADR-0046). The page is named for what could later join it (other advice from the
  papers), but only food and drink limits are on it now.
- **"I have read and understand"** replaces "Looks right" on the allergy card and "These match my
  papers" under the warning signs and the special notes. "Remove" and "Fix it" stay, for an item the
  app read wrongly. Behind the button it is the same "confirm" decision, so nothing downstream
  changes: for these three kinds the click means "read", not "verified". Medicines, visits, tests
  waiting, phone numbers and food and drink limits keep their checking words.
- **The quote box is removed** from every confirmation card. Each card shows only "From your papers,
  page N". This is a change to `CLAUDE.md` section 2, which said items are shown next to the original
  line. What stays: the quote is still saved with each item, the app's own check still looks for it in
  the page text, and an item whose words could not be found still shows the warning "We could not find
  these exact words in your papers. Please check this one carefully." The Summary still lists anything
  the patient removed or fixed.

## Alternatives considered

- **Show the whole original table row instead of removing the box.** It keeps the evidence and fixes
  the cut-off, but needs a way to rebuild a wrapped row from the PDF. The owner chose to remove the box
  for now. It can come back later, and the quote is still stored for that.
- **Keep the food and drink limits on the Summary as well.** Rejected: the same text in two places.
- **Ask the patient to tick a box to say they have read the warnings.** More friction for the same
  meaning as the button.

## Consequences

- **The patient has less to check a value against.** On the confirmation card they see the extracted
  value and a page number, and compare with their own copy of the papers. The not-found warning and the
  stored quote remain the safety net. This matters most for dose and how often; those are shown in large
  tiles for the same reason.
- "I have read and understand" is a statement by the patient, recorded as the same confirmation as before.
  Nothing records that they read it more carefully, and nothing should claim that they did.
- The review step at the end still counts items as "Looks right", "Fixed" or "Removed" for all kinds.
- Ask, the schedule, the calendar and the stored profile are unchanged.
