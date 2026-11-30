# ADR-0052: The confirmation screen shows one step at a time, with some items checked together

- **Status:** Accepted by the project owner's request, 2026-11-29. Teammate review is still needed.
- **Date:** 2026-11-29
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It changes how CLAUDE.md section 2's "the patient confirms, edits, or removes
  each item" is carried out. Every item is still decided.

## Context

The confirmation screen was one long scroll of cards, one per item. A paper like Patient 1's has 22
of them, and the patient had to tap "Looks right" or "Remove" on each: six warning signs, three phone
numbers and three diet limits, one after another. Two problems:

- It is a lot to look at, and the fixed "Looks right" buttons all look the same, so careful checking
  of the items that matter (a dose, a date) gets lost among the ones that don't.
- For warning signs, the patient can only check that the app's copy matches the paper. They cannot
  check it medically. One tap per sign adds effort without adding much safety.

What the patient's check does protect: a wrong dose or time, a wrong date or doctor, a wrong 911 or
care-team label, an invented line. These feed the schedule, the calendar, the Summary and the safety
gate's own warning signs.

## Decision

The screen shows **one step at a time**. After "Looks right", "Remove" or a fix, the next step appears.
There is a progress line ("Step 4 of 13 · Medicine") and a Back link. The last step is a review.

- **One step per item** where one wrong value is dangerous: each medicine, each allergy, each
  follow-up, each pending test.
- **One step for a whole group** where the check is "does this match my paper": all the warning
  signs, all the phone numbers, all the diet limits, all the special notes. Every item in the group
  still shows its own quote, label and "Fix it", and can be removed on its own. One button, "These
  match my papers", confirms every item that has not been removed.
- **The review** shows how many items were kept, fixed and removed, lists each removed or fixed item
  with a "Change" link (which returns straight to the review after the decision), shows the
  missed-medicine warning with its tick box (ADR-0051), and holds the Confirm button.
- **No forward skipping:** the only way to move on is to decide. The old "Mark everything left as
  Looks right" button is gone, because in a one-at-a-time flow it would only skip the checking.
- Under each "Remove" the screen says what it does: it only takes the item out of AfterCare, the
  papers stay as they are, and anything removed or fixed is listed on the Summary under "Changes need
  checking".
- Follow-up lines say what they are: "When: ..." and "Where or with whom: ...". The papers' "with"
  field holds the place, the doctor, or both, so the label says so.

**The backend is unchanged.** It still requires a decision for every item, exactly once. The grouped
button simply sends "confirm" for each item in the group. Nothing is confirmed by default.

## Alternatives considered

- **Every item its own step, warning signs included.** 22 steps for Patient 1. The extra taps check
  nothing the grouped step does not.
- **Keep the long scroll.** The problem that prompted this.
- **One tap confirms everything.** It would stop the patient looking at a dose or a date at all.
- **Group medicines too.** A wrong dose is the dangerous mistake, so each medicine keeps its own step.

## Consequences

- Patient 1 goes from 22 cards to 13 steps plus the review.
- The "Looks right" count for a group item means "matches my papers", which is all a patient can
  check for it.
- A patient who removes or fixes anything still triggers the "Changes need checking" handling of
  ADR-0046; this ADR does not change it.
- If a new section is added, it must be placed in `PER_ITEM_SECTIONS` or given a group intro in
  `ui/content.py`; a test fails otherwise.
- The step order follows `SECTION_ORDER`: medicines, allergies, warning signs, follow-ups, pending
  tests, phone numbers, diet limits, special notes.
