# ADR-0050: Show allergies, pending results and special notes, as the papers state them

- **Status:** Accepted by the project owner's request, 2026-11-29. Teammate review is still needed.
- **Date:** 2026-11-29
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It adds to the extracted items listed in CLAUDE.md section 2.

## Context

Discharge papers carry three kinds of information the app ignored:

- **Allergies**, including the plain statement that there are none ("No known drug allergies").
  Patient 1's PDF has this line.
- **Tests still pending at discharge** and who will give the result. A patient or caregiver who
  does not know a result is still coming cannot ask about it.
- **Special notes** the papers flag about care: a fall risk, a kidney problem with some
  medicines to avoid, a blood thinner, an infection risk.

None of these was listed in CLAUDE.md section 2 (the MVP) or in its deferred list. They were
left off, not ruled out. The extraction schema had no place for them, so the app did not read
them even when the paper contained them. The three PDFs added in #37 show the gap.

## Decision

Extract and show three more kinds of item, each with its source quote and page like every other
item, each confirmed by the patient, and each shown in the papers' own words:

| Section | What it holds | Where the patient sees it |
|---|---|---|
| `allergies` | Each allergy and its reaction as written, or the papers' words that there are none | Confirmation screen, Summary ("Allergies in your papers") |
| `pending_results` | A test whose result is not back, and who will give it (as written) | Confirmation screen, Summary ("Tests still waiting for results") |
| `alerts` | A precaution the papers flag, in their own words | Confirmation screen, Summary ("Special notes in your papers") |

**What the app does not do (the owner's decision, 2026-11-29).** It never checks an allergy
against a medicine, a food or anything else, and never says that something is, or is not, safe
for the patient. That is a clinical judgment: it needs knowledge of drug families the app does
not have, and "no known allergies" does not make a medicine safe. A question like that goes to
the pharmacist or care team, as dose questions already do. This is the same rule as CLAUDE.md
section 1 ("It never diagnoses, prescribes, or tells anyone to start, stop, skip, double, or
change a medicine"), and a test checks that adding an allergy changes no medicine card and no
schedule.

**Details**
- Stored as JSON items in the existing `ProfileItem` table, so there is **no database
  migration**. Edits and removals keep the same before-and-after history as every other item
  (ADR-0046).
- "Tests still pending: None" is not an item. An empty list cannot tell "the papers say none"
  from "the papers do not say", so only a real pending test is stored. The allergy statement is
  kept because "no known allergies" is itself something the papers say.
- Ask can find these items as search text, built from the confirmed profile like the diet
  limits. ADR-0046 still decides what Ask releases. The confirmed text may also appear in the
  profile text given to the model, labelled "as the papers state them".
- **Prompt v3** (`extraction_system_prompt_v3.txt`) is v2 plus three rules (11 to 13) and nothing
  else, and a test checks that. **(Update 2026-11-29: v3 became the default, see the end of this
  ADR.)** `EXTRACTION_PROMPT_VERSION=v3`
  selects it. v3 includes v2's status rule (ADR-0049). v2 and v3 become the default only after
  `python -m tests.eval.extraction_eval` has run on the real model with no regression.
- **Known limit:** the three new lists are part of the schema the model is given, so a model
  running the v1 or v2 prompt may fill them without any rule. Every item still has its quote
  checked and must be confirmed by the patient. The rules and the real-model check come with v3.
- The extraction answer keys and the comparison script now check these sections, and the
  Patient 3 and 4 test PDFs have a special note (and Patient 4 a pending culture) to find.

## Alternatives considered

- **Leave them out (what happened before).** The patient never sees an allergy line or a pending
  result that the papers state.
- **Check allergies against the medicine list.** This is advice the project forbids, and a wrong
  "safe" could do harm. Rejected.
- **Store "None" for pending results.** It cannot be told from silence. Rejected.
- **One "other notes" section for all three.** The Summary needs separate headings, and a
  patient looking for an allergy should find it under "Allergies".

## Consequences

- The confirmation screen has three more groups (it shows only the ones that have items).
- A future section is added in the same few places: the schema's section list, the confirmed
  profile, the Summary, the chunker, the profile text, and the confirmation screen's titles and
  fields. A test checks that the screen's titles and fields cover every section.
- The output validators and the safety gate are unchanged.
- Quote checking, confirmation and edit history work for the new sections without extra code,
  because they loop over the shared section list.
- CLAUDE.md section 2 is updated to list them.
- **Risk:** the model may miss an allergy or invent a note. The quote check flags an invented
  quote, and the patient sees each item next to the original line. A missed allergy leaves the
  patient where they were before this change, with the paper in their hand.

## Update (2026-11-29): the model fills one `notes` list

The first real-model run after this ADR was merged failed on **every document**: the model service
refused the request with "The compiled grammar is too large". The unit tests could not see it,
because they use a fake model. Tiny test calls found the cause: the three new lists (allergies,
pending results, alerts) pushed the schema over the service's size limit. The two new statuses were
fine, and a single list for all three kinds was accepted.

So the model now fills **one `notes` list** (`ExtractionResult`, each note has a `kind`: ALLERGY,
PENDING_RESULT or ALERT), and code splits it into the three lists (`to_profile`). Everything after
extraction is unchanged: the profile still has separate allergies, pending results and alerts, with
the same sections, quote checks, confirmation and Summary. A test now keeps the schema the model
fills small (at most 8 object and enum types; 7 is known good, 10 was refused) and proves the
conversion loses nothing. Prompt v3 was edited in place for this (its rules 11 to 13 now say
`notes, kind ...`); it had not been used or made the default, so no result is affected.

**Lesson:** a change to what the model is asked to fill must be tried on the real model before it
is merged, and not only against the fake. `python -m tests.eval.extraction_eval` does that.

## Update (2026-11-29): v3 is the default

The three-run check on the real model (claude-sonnet-5-5, the four test PDFs, 12 extractions)
passed the criteria set beforehand: every extraction succeeded; Patient 1, the control, had no
problem in any run; no medicine was missed or added, no end date invented, nothing unsafe, no false
alarm from the missed-medicine warning, and no guessed status. Patient 2 differed from its answer key in
the same two ways in all three runs: oxycodone read as NEW (not AS_NEEDED, though its as-needed flag
is set and v1 did the same), and "Stop meloxicam while taking rivaroxaban" read as PAUSED (not
STOPPED). Neither gets a reminder, so neither is a safety problem; both are left as judgement
differences in the answer key. `extraction_prompt_version` now defaults to `v3`, and `v1` and `v2` can
still be chosen. The answer key and results are in `prompts/PROMPT_LOG.md`.

