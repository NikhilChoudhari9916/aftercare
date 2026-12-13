# ADR-0080: Complete paper instructions and faithful reminders

- **Status:** Implemented locally by request; review and merge pending
- **Decider:** Rekha
- **Extends:** ADR-0040, ADR-0042 and ADR-0072

## Context

I checked the reported Summary, Schedule, calendar and visit-display issues against the four
synthetic discharge PDFs. The complete-instruction display depended on a medicine-list tool
that requires explicit status markers. That requirement is appropriate for the tool's complete
status-list answers, but it prevented the display from showing supported bullet and prose
instructions. The reminder defaults also treated every eight hours as morning, midday and
evening, which does not preserve the interval.

## Decision

I added a separate original-instruction reader for display. It reads bounded medicine sections
from the current patient's current document. It keeps complete instructions, excludes injected
text and replaced items, and never infers a medicine status or purpose. The existing strict
medicine-list answer tool keeps its original checks.

I kept the already recognised eight- and twelve-hour reminder counts, but removed their
generic default clock times. A saved plan must preserve the interval overnight as well as
during the day. Other unclear frequencies keep the existing patient-choice behaviour. Strength
is labelled as strength, and the full verified instructions appear alongside it.

I kept raw visit evidence unchanged and separated its readable column order from the original
quotation. Bullet visits can be complete without a final full stop. Shared paragraphs appear
once in Visit prep. A relative call-to-schedule instruction is not presented as a booked date.

I recognise explicit 24-hour appointment times such as `@ 1400`. A follow-up dated before
discharge is flagged and omitted from the calendar until a valid corrected booking is saved.
I do not infer a replacement date. The paper conflict remains visible when a saved booking is
used instead.

I changed emergency-source presentation so a tier label alone cannot become the claim that the
papers explicitly say “call 911.” The original destination is shown instead. The emergency
gate, classifier, validators, prompts and specialist-agent defaults are unchanged.

I allow focused instruction excerpts at complete sentence boundaries when they have independent
context. Dependent references and ambiguous layouts retain the complete passage. The full
original passage remains available as evidence.

## Verification

I added regressions using the actual four synthetic PDFs, backend endpoints, calendar parsing
and UI content helpers. They cover source boundaries, replaced items, patient isolation, full
tablet instructions, food qualifiers, overnight interval spacing, wrapped visit cells and the
conflicting appointment date. The local test record is in
[the workflow report](../assignment6/four-paper-workflow-fixes.md).
