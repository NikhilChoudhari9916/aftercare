# ADR-0061: The model words the medicine-list answers too; code checks the list is complete

- **Status:** Accepted by the project owner's instruction, 2026-12-01 ("make this project agentic").
  Teammate review is still needed, and **the live evaluation of this change has not been run**
  (see Consequences).
- **Date:** 2026-12-01
- **Deciders:** Nikhil (project owner)
- **Supersedes in part:** ADR-0047, only where it says the two list questions ("which medicine is
  new?", "what are my medicines / what are they for?") are answered by a graph step that the model
  does not write. ADR-0046's idea that Ask shows only code-chosen excerpts is not applied here, as
  already decided in ADR-0059.
- **Unchanged:** ADR-0046's edit history and disputed-value rules, ADR-0048 (the FDA purpose reply,
  see below), ADR-0059 (the last gate), the fixed 911 text, the safe fallback.

## Context

After ADR-0059, most of Ask is written by the agent, but two list questions still skipped it. A
graph step read the original medicine rows and a template wrote the reply. That kept the model out of a
place where it could invent, but it also meant that part of the app is not agentic, and the live run of
2026-12-01 showed the cost of the rest: 7 of 22 questions ended in the safe fallback. Code-written
replies also had a second flaw: four of them began a "needs the care team" reply with the generic
"call your care team or your pharmacist" line instead of the contact's name and number that
CLAUDE.md section 5 requires (found by eval case D2).

One thing in a list is easy to get wrong and hard to notice: a medicine left out of "what am I taking?".
A model can do that, and none of the output validators looks for it.

## Decision

- **In model mode (`ANSWER_RELEASE=model`, the default) a list question goes through the agent like any
  other question.** The agent has a third read-only tool, `read_original_medicine_entries` (the whole
  medicine list from the original pages, patient-scoped), beside `search_patient_document` and
  `get_confirmed_medicines`. Its answer passes the same safety gate, validators, paper-support check and
  last gate as every other answer.
- **Code checks the list is complete.** After the answer is released, code reads the original rows
  again. If the answer does not name every medicine the question asks about (the first word of each
  name; only the NEW rows for "which is new?"), the model's wording is dropped and the code-written list
  is shown instead. The same code list is shown if the last gate blocked the answer or the model could
  not answer at all (a failed call, a timeout, two failed checks). A list question therefore never gets
  worse than the old behaviour, and a left-out medicine is never shown.
- **If the table layout is not recognised** there is nothing to check against, so the regular checks stand
  alone, as for any other question (ADR-0047 already sent such tables down the regular path).
- **Every reply that code writes for a Tier 2 patient leads with the care team's name and phone number**
  from the confirmed profile, through one helper (`app/qa/care_lead.py`): the clarifying reply, the
  "changes need checking" reply, the code-written list and purpose replies, and the blocked-answer
  replies of both release modes. Only a profile with no contact that has a phone gets the generic line.
- **`ANSWER_RELEASE=excerpts` keeps the fixed list answers of ADR-0047**, so the two modes can be compared.
- **Answer prompt v12 is drafted, not adopted.** It is v11 with six answer-shape rules added (start with
  the fact, a tag on every fact sentence, one fixed "not stated" sentence, short sentences, the care team
  lead on its own, one clean follow-up block). `answer_prompt_version` stays `v11` until the evaluation.

## What stays code-written, and why

- The 911 text, the safe fallback and the clarifying question: fixed on purpose. The model adds nothing
  to a question or an emergency line, and a wrong word on a possible heart attack costs too much.
- The care team's name and number: they come from the patient's confirmed papers.
- **The FDA label purpose reply (ADR-0048) stays code-written.** This is the one place a model wording
  is not allowed yet, and it is a gap, not a belief that the model cannot write it. The last gate
  releases an answer only if every source it cites is a verified original paper passage, and the answer
  prompt forbids `[L#]`. A label is not paper evidence. To let the model word a label answer, the gate,
  the validators, the paper-support check, the prompt and the "From the drug label" tag would all have to
  accept a label source. That is a larger change to safety code and needs its own decision.

## Alternatives considered

- **Route lists through the agent with no completeness check.** A left-out medicine would go unnoticed.
- **Keep the fixed list answers.** Safe, but the owner wants the project agentic, and the code list
  remains as the safety net anyway.
- **Let the model word the label purpose reply now.** See above: it needs the gate to accept a label.

## Consequences

- **Unevaluated.** Like ADR-0059, this is a default that has not had a live run. The old fixed path is
  one environment variable away, and the list questions have the code list as a floor. The medicine-list
  eval cases should be added when the evaluation is run.
- A list question now costs the model calls of an ordinary question (about 2 to 4 cents, measured on
  2026-12-01) instead of three short safety readings.
- The completeness check is by name, so a model that writes "water pill" and not "furosemide" is
  replaced by the code list. That is safe, and it may happen often until the prompt asks for names.
- The agent has one more tool. It is read-only and patient-scoped like the others, and the six-call
  limit still applies.
- The care team lead fix changes five code paths, and it strengthens one older test, which had asserted
  the generic line for a profile that has a phone.
