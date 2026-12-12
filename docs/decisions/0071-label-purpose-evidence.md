# ADR-0071: Keep label wording and cite original medicine-status evidence

- **Status:** Implemented locally by request; review and merge pending
- **Decider:** Rekha
- **Supersedes:** ADR-0069 only for its code-written label fallback and supporting stop/pause statements

## What I found

I reproduced two problems with synthetic examples. The label checker accepted “is used to treat
pain” when its copied evidence said “not indicated for pain”. It also accepted a reversed
blood-pressure effect and an exaggerated benefit. A real quote and matching condition words
did not establish support for the proposed explanation. Separately, stopped and paused medicines
lost their paper citation when the answer was formatted.

These were controlled offline reproductions, not reports of incorrect answers seen by participants.

## My correction

In the code-written purpose fallback, I require the complete original label purpose before
accepting proposed wording. Only case and whitespace may differ; the displayed text comes from
the original source. Anything else uses the
existing original-label excerpt. The display boundary repeats this check. I keep FDA information
labelled as general information and do not infer a patient's reason for taking a medicine.

For stopped and paused medicines, I compare the confirmed status with the status in the verified
original medicine row. A matching row supplies the paper citation and the original evidence text.
If the status cannot be verified, I ask the person to check their papers or contact their care
team instead of presenting a stop or pause instruction. The original-row reader now recognises
an explicit PAUSED marker.

## Why I chose this

More word patterns would block particular examples without establishing the meaning of other
paraphrases. A second model's approval would also remain an evaluation signal rather than proof.
I use the original label wording for this path until a separately reviewed approach supports
plain-language explanations. This makes some descriptions less simple to read.

## How I check it

I added offline regression tests for negation, direction, benefit strength, missing qualifications,
direct formatter input, missing status evidence and a status that disagrees with the original row.
Ask endpoint tests use fake model and FDA responses to check the actual answer, citations and
original-page evidence. I also run the wider offline suite and lint checks.

I kept ADR-0070's separately checked agent-written answer path and ADR-0068's interface changes.
The endpoint regressions exercise the code-written fallback after the agent becomes unavailable.

The existing benchmark and participant results remain historical. This correction does not
establish the quality of every answer or replace a deployed or live-model evaluation.
