# ADR-0072: Keep complete original instructions in the local walkthrough

- **Status:** Implemented locally by request; review and merge pending
- **Decider:** Rekha
- **Supersedes:** none; corrects the original-evidence implementation

## What I found

I found four issues while testing the real backend with the synthetic Patient 1 document:
the medicine card reduced acetaminophen to its tablet strength, an appointment answer returned
a broad page excerpt, visit quotations lost continuation lines, and weighing appeared under
food and drink.

## My changes

- I keep the extracted strength unchanged and label it as strength. The Summary card also shows
  the complete verified original medicine entry, so the tablet range, maximum and qualifications
  remain visible. I do not calculate a replacement dose or trust an extracted quote as a complete
  instruction. Missing or injected source rows do not supply an instruction.
- I read complete original visit rows from the current patient's current document version.
  Table continuations are retained, row names and boundaries are checked, and prose keeps the
  complete bounded paragraph. Unverified or incomplete entries produce a review notice. Original
  edited/removed rows still mark boundaries, but cannot become current evidence.
- If generated drafts fail, I prefer a uniquely matched original visit row over the broad
  excerpt. The whole row must already occur in the current verified retrieved passage. Its page,
  citation and original evidence stay attached. Urgent, medicine and ambiguous questions do not
  use this narrowing step.
- I show daily weighing under Other care instructions. The sodium and fluid limits stay on
  Recommendations. Confirmation uses a broader care-instructions label for mixed extracted items.

The source wording remains authoritative. This changes presentation and bounded source selection,
not the safety tiers, prompts, models, patient choices or calendar rules. Unsupported layouts ask
for review rather than presenting a shortened extraction as a complete instruction.

## What I checked

I added regressions using the actual synthetic PDF and a deliberately partial extraction. They
cover the tablet range and maximum, continuation lines, unrelated-page exclusion, missing text,
changed visits, a second patient's records, ambiguous questions, source injection and rejected
model drafts. The UI client retains the new original-instruction field.

The full offline suite passed 2,694 tests after incorporating the latest main. I also checked Summary, Recommendations and Visit prep
in the browser using the previous live extraction. Two fresh real-model questions passed: the
cardiology answer showed the relevant complete row, and the acetaminophen answer included the
range and daily maximum with paper citations. These two questions are a focused retest, not a
new full benchmark or proof of all possible model outputs.
