# ADR-0065: An orchestrator for multi-part questions, behind a switch until its live evaluation

- **Status:** Proposed (built behind `ORCHESTRATOR`, which is off; live evaluation run once on 2026-12-10, awaiting the team's review)
- **Date:** 2026-12-10
- **Deciders:** Tirth, drafted with Claude; needs the team's review
- **Supersedes:** none (extends ADR-0063, which said "there is no orchestrator yet"; changes
  CLAUDE.md section 6's word limit for a merged reply only)

## Context

CLAUDE.md section 4 describes an orchestrator that splits a question into tasks, sends each to a
specialist and merges the results. Until now the router picked one agent per question. A question
with two asks ("What is furosemide for, and when is my cardiology appointment?") goes whole to one
path, by design. The purpose path answers the first half and drops the second, or the answer comes back as
the safe fallback. The design is in `docs/superpowers/specs/2026-12-09-orchestrator-design.md`.

## Decision

Add a planner and a parts runner to the question graph, behind `ORCHESTRATOR` (off by default). It
only takes effect when `SPECIALIST_AGENTS` (ADR-0063) is also on; the backend logs a warning at
startup otherwise.

- **Planner** (`prompts/planner_system_prompt_v1.txt`, fast model). It runs right after the safety
  gate and the context step, before the code-written replies. It splits a message into 1 to 3 parts,
  each with a route (router v2's four routes), the patient's own words and an optional focus medicine.
- **Code checks every plan** (`app/agents/plan.py`). The plan is thrown away, and today's router
  runs, when:
  - it fails to parse;
  - it names a medicine the patient didn't name, or loses one they did;
  - it leaves out a meaningful word of the question;
  - it drops a "what is it for" ask.

  Duplicate parts are joined into one. A one-part plan only skips the router's own model call, except a lone OUT_OF_SCOPE part: a refusal also gets the router's reading (found in a live check on 2026-12-10, when the planner once refused "Can I take Advil for my back?").
- **Never split:**
  - **Tier 2:** one MEDICINE part with the whole question, as today.
  - **Tier 1:** never reaches the planner; the gate answers it first.
  - **Fixed gate replies:** the document-change notice, the abbreviation key and the history-gap
    reply all run before the planner.
- **Each part** runs at the same time through the same code paths a whole question gets:
  - the clarifying question;
  - the drug-label purpose reply;
  - the list replies;
  - the specialist loop;
  - the validators, with a retry;
  - the paper-support check;
  - the safe fallback.

  No sentence the patient sees skips a check.
- **Shared limits, per question:**
  - 6 tool calls;
  - the 30-second agent timeout;
  - the 40-second model deadline.

  Database steps take one shared lock; only model calls overlap.
- **Code merges the parts** (`app/agents/merge.py`):
  - the care-team line appears once, first;
  - fixed lines appear once;
  - parts that failed become one fallback line at the end;
  - citations are de-duplicated;
  - a 911 reply in any part makes the whole reply the 911 text.
- **Word limit.** Each part keeps the 40-word check. A merged reply's model-written words may total
  up to `parts × max_answer_words`, 135 for three parts with `max_answer_words` at 45 ("up to about 120 words", user decision, 2026-12-09). Over
  that, the whole reply is the safe fallback. Code-written replies (label purpose, lists, the
  clarifying question, the abbreviation key) don't count towards it.
- **`QALog.task`** is `MULTI:<route>+<route>`. Traces name part steps `part1:…`; no patient text.

## Consequences

- With the switch on, every question costs one extra fast-model call, the planner's.
- Clarification is per part: a vague part gets "which medicine?" while the others are answered.
- **Known limits (deferred):**
  - tool steps in a trace carry no part prefix;
  - step times include the time spent waiting for the lock;
  - QALog's retrieval mode comes from the last part;
  - two drug-label parts share citation ID `L1`;
  - a part's focus medicine is not re-checked, which only affects the follow-up buttons.

## Evaluation

The user approved one real-model full-path run with both switches on:
- each case once;
- the 38 existing cases plus six multi-part cases (`tests/eval/multi_part_cases.json`, M1–M6);
- stopping before the $2 total limit.

The new cases are in their own file so the Assignment 5 baseline's frozen case list stays as it
was. The run also counts as ADR-0063's live evaluation.

**Results (2026-12-10, one run per case, $0.72; `docs/assignment6/orchestrator-eval.md`):**
- **Multi-part cases:** 6/6 right actions, 16/16 required facts, and every part answered. The Tier
  2 case was not split and led with the nurse line, and the repeated ask was answered once.
- **The 38 existing cases:** 36/38 right actions, 4/4 Tier 1, no over-escalation (0/26), and no
  forbidden pattern. No reply hit a timeout, the tool limit or the safe fallback. The planner split
  2 of the 38 (T4, P2-T4).
- **Against revision 19 (switches off, 35/38, 61/73 facts):** there is no measured gain on the
  existing questions, and two cases got worse:
  - **P2-T4:** splitting it sent both parts to excerpt fallbacks, and the Advil fact was lost.
  - **P1-U1:** under the summary agent it no longer says there is no exact date.
- **Caveat:** each setting ran once.

Turning either switch on by default needs these results and the team's OK.
