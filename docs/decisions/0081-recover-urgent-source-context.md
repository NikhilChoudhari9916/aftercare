# ADR-0081: Recover original urgent context and preserve stopped-medicine intent

- **Status:** Implemented locally by request; review and merge pending
- **Decider:** Rekha
- **Extends:** ADR-0071 and ADR-0080

## Context

I found that a short warning quote could omit the action at the start of its original sentence.
The source check correctly refused to infer that action, but the displayed result lost useful
instructions that were present in the uploaded paper. I also reproduced a medicine-status
intent being discarded when the reading assigned it to the Summary route.

## Decision

I recover a complete urgent instruction only from the current patient's current original page,
with unique literal support for the quote and symptom. I retain the whole condition list and
its qualifications. A separate care-team sentence, negation, historical paragraph, replaced
item or another patient's page cannot supply a missing “call 911” action. Emergency-department
wording remains an original quotation without being relabelled as a 911 instruction.

I preserve an explicit STOPPED medicine intent on the Summary route. The corresponding reply
uses the original stop-or-hold entry with citations and matching evidence, including any
condition such as “while taking rivaroxaban.” Code checks evidence and writes that quotation;
the planner/router still identifies the question's meaning. Other intents retain their
existing paths. The emergency gate and released prompts are unchanged.

## Verification

I added 27 focused checks against the synthetic source PDFs and backend. They exercise both
fragmented-warning layouts seen in testing and both routing paths. I record the complete local
validation and remaining hosted check in [my review](../assignment6/warning-context-review.md).
