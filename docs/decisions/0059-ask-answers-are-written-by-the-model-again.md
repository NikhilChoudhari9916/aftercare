# ADR-0059: Ask's answers are written by the model again, behind the checks, with the original wording shown beneath

- **Status:** Accepted by the project owner's instruction, 2026-11-30. Teammate review is still needed,
  and **the live evaluation of this mode has not been run yet** (see Consequences).
- **Date:** 2026-11-30
- **Deciders:** Nikhil (project owner)
- **Supersedes:** the answer-release rule of ADR-0046 ("the model's clinical wording is never
  released"). Everything else in ADR-0046 stays: retrieval proves provenance from the current original
  pages, edits and removals keep their before and after history, and disputed values stop Ask and the
  calendar. ADR-0047 (fixed medicine-list answers) and ADR-0048 (the FDA purpose reply written by code)
  are unchanged.

## Context

ADR-0046 (2026-11-21) stopped Ask from showing anything the model wrote, because a support reviewer
once approved an inference: an evening instruction became "it helps you sleep". Ask then showed original
excerpts only. The owner has decided that this is an AI application, and that the model should answer.

The risk that ADR-0046 answered has not gone away: a fluent sentence can pass a model's review and still
say something the papers never said. This ADR accepts model-written answers and adds protections that
are in code, because a model reviewing a model shares its blind spots.

## Decision

- **The model's answer is released** when it has passed everything that already ran before release: the
  safety gate, the output validators (doses, times and names match the profile, no dose-change advice, no
  diagnosis, length and reading level, the care team lead for Tier 2), and the paper-support check.
- **Last gate, in code (`release_answer`, `app/qa/excerpts.py`).** The answer is released only if:
  1. every source it cites is a verified original passage of this patient's papers (not a label, not
     an invented ID, not a passage containing text aimed at the AI);
  2. for a purpose question, at least one cited passage states the purpose outright, as in ADR-0046;
  3. **it uses no condition, symptom or "reason" word that the cited passages do not use.** A list of
     about forty such words (sleep, pain, blood pressure, heart, infection, swelling and so on) is
     checked against the cited passages. This is what stops "take it in the evening" from becoming "it
     helps you sleep", whatever the support reviewer says; and
  4. an answer with no source is released only if it is one of the fixed replies ("your papers don't
     say"). Anything else becomes the fixed "I couldn't verify an answer in the original document text."
- **The original wording is shown beneath every answer.** The response carries the cited original
  passages as `evidence`, whole and unaltered, so a negation is never cropped. The Ask page shows them
  under "See the original wording in your papers", each tagged "From your papers, page N". A patient or a
  reviewer can always see the words an answer rests on.
- **A switch back.** `ANSWER_RELEASE=excerpts` restores ADR-0046's behaviour (original excerpts only)
  without a code change. The default is `model`. The switch exists so the two modes can be compared in the
  evaluation and so the team can turn model answers off quickly.
- **Unchanged:** the fixed 911 text first, the care team lead for Tier 2, the deadline for a question's
  model calls (ADR-0058), usage counting (ADR-0055), the answer prompt v11, and the fixed follow-up buttons
  (the model's own follow-up suggestions are still not released).

## Alternatives considered

- **Keep ADR-0046.** Safest, but the owner decided against it: answers read as quoted paper, not as
  help.
- **Release model wording with no new gate.** That is the situation ADR-0046 was written to end.
- **A stricter support-check prompt only.** Planned (next change), but it is still a model's judgment,
  which is why the code guard and the visible evidence come first.

## Consequences

- **The risk is lower, not gone.** The word guard is a list: an invented claim that uses a word not on it
  passes the guard. It is also strict: an honest paraphrase that uses a listed word the passage spells
  differently (for example "cardiac" for "heart") is replaced by the fixed "could not verify" reply. The
  list should grow from the evaluation.
- **The live evaluation has not been run.** The answer prompt v11 has never had a full real-model
  before-and-after comparison (`CLAUDE.md` section 7). Before this mode is relied on, the 31 cases
  (three runs each) must be run in both modes under an agreed spending cap, checking the right action,
  required facts, unsupported claims, over-escalation and answer length. Until then this is an
  unevaluated default.
- **Next changes, each separate:** a stricter paper-support prompt ("stated, not implied"), allowing the
  model's own follow-up suggestions behind the validators (closing review item F5), and the evaluation
  runner reporting tokens and cost for the answer cases.
- Original passages can be long, so the evidence is collapsed by default and the answer itself stays short
  (the validators' length limit applies).
- Patient text is not logged. The evidence is returned to the signed-in patient only, never copied into
  `QALog` or the usage table (ADR-0031).
