# ADR-0066: Ask keeps answering after an edit, without the edited item

- **Status:** Accepted by explicit user instruction, 2026-12-10 (team review pending). Superseded in
  part by ADR-0075: an edited item is no longer withheld; it is used with the patient's values
- **Date:** 2026-12-10
- **Deciders:** Tirth, drafted with Claude; needs the team's review
- **Supersedes:** in part ADR-0046 (its rule that one edit or removal stops the whole Ask path,
  and that search drops all original text after an edit)

## Context

Under ADR-0046, a single edit on the confirmation screen (for example, changing a care-team
phone line's hours from "weekdays 8 a.m. to 5 p.m." to "8:00 AM to 5:00 PM") made every Ask
question return the fixed "Changes need checking" comparison. No agent, search or answer ran
until the patient re-uploaded the papers. ADR-0046 itself listed this as a known consequence. In
local testing on 2026-12-10 it stopped every question, including ones unrelated to the edit, and
the user asked that Ask never stop like this.

ADR-0046 already withholds edited items from the confirmed profile used by summaries, schedules
and tools. The stop added nothing there. Its real job was to keep the disputed original value and
the user's edit out of answers, and that can be done for the edited item alone.

## Decision

When the edits are recorded (a `ProfileChange` row exists for each one), Ask answers as usual,
with three limits:

- **The edited item is left out everywhere Ask looks.** It was already removed from the confirmed
  profile. Search now indexes the original papers minus every passage that holds the item's
  source quote, or any changed before-value of four characters or more (`edited_item_markers`).
  A removed item, or an edited medicine, is also hidden wherever it is named: its name, other
  names and the first word of a medicine's name. A medicine's dose can sit beside its name in
  any row. An edited contact or visit keeps passages that only name it, so "call the nurse line"
  instructions stay searchable. The user's edited value is never indexed.
- **A fixed note follows every answer:** "You changed some details from your papers. Those
  changed details are not used in this answer. Open Summary to review them." Code adds it after
  the validators and the merge. It does not count toward the word limit, and the Tier 2 care-team
  line still comes first. The full comparison stays on Summary and Review.
- **The 911 text never changes.** An emergency reply gets no note.

Unchanged from ADR-0046:

- A legacy profile whose edit history cannot be recovered still withholds every clinical item.
  Ask still shows the notice instead of answering (`review_blocks_answers`), because an empty
  profile can answer nothing truthfully.
- The calendar export stays blocked while an edit is unreviewed.
- The original-medicine-list tool still refuses a list with an edited medicine, because its
  completeness count fails. The code-written list then falls back to the normal path.
- The last gate, the validators and the emergency gate are unchanged.

An index built under the old rule (empty because of an edit) is rebuilt once on the next search.
`RetrievalState.include_document_text` keeps its stored meaning (False after an edit). The
indexer now treats "edited, with recorded history" as permission to index the papers minus the
edited items.

## Alternatives considered

- **Remove the stop entirely**: edited values could reach answers, and the disputed original
  value would be searchable. Rejected.
- **Only clear the test patient's edit**: fixes one demo, but leaves every real edit stopping Ask.

## Consequences

Questions about anything other than the edited item now get normal answers. A question about the
edited item usually ends in the "could not verify" or excerpt fallback, followed by the note. That
is the intended outcome, since the papers' value is disputed. Marker matching can hide a passage that
only shares a value with the edited item (for example a dose string such as "25 mg"). This is a
deliberate trade for safety. An edited or removed care-team contact is also missing from the
profile, so a Tier 2 reply leads with another listed contact, or with the generic line if there
is none. The Assignment 5 baseline fingerprint must be re-captured, because `app/` changed. No prompt, model setting, dependency or emergency rule changed. The live
model evaluation has not been run for this change.
