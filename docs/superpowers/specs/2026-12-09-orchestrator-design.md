# Orchestrator for multi-part questions: design

Date: 2026-12-09. Owner: Tirth (Assignment 6, orchestration). Status: draft for approval.

## Intent and why

CLAUDE.md section 4 plans an orchestrator: it splits a question into tasks, hands each task to a
specialist agent and merges the answers. ADR-0063 built the summary and schedule specialists
(behind `SPECIALIST_AGENTS`, off by default) but left the orchestrator for later. Today the router
(router prompt v2, a small fast model) picks one route per question. A question with two parts
("What is furosemide for, and when is my follow-up visit?") goes to one agent, which often answers
one part only or fails the 40-word check. That ends in the safe fallback.

The orchestrator should let AfterCare answer a question with two or three parts, each part by the
right specialist. Every sentence the patient sees must still pass the same checks as today.

## Goals

- A planner (the small fast model) turns one question into 1 to 3 parts. Each part has a route
  (MEDICINE, SUMMARY, SCHEDULE, OUT_OF_SCOPE), its own question text and an optional focus medicine.
- Each part runs through the existing specialist path: agent → tools → validators → one retry →
  per-part fallback (verified excerpt, code list or the safe fallback line).
- Parts run at the same time, inside the question's existing 40-second deadline and one Ask slot.
- Code merges the parts. The care-team line comes first, once, if any part needs it. Then each part's
  answer in the planner's order, with its citations.
- A one-part plan gives exactly today's single-route behaviour.
- With the `ORCHESTRATOR` switch off, nothing changes at all.

## Non-goals

- No change to the safety gate, the Tier 1 text, the classifier, the red-flag list or any validator.
- No new specialist (diet and physiotherapy agents stay deferred, ADR-0025).
- No change to the answer prompts (v11, summary v1, schedule v1). Only the planner prompt is new.
- No change to code-written paths that run before the router (emergency, paper term, document
  changes, label purpose, list questions, clarify reference). They keep handling their questions
  whole.
- Not turned on by default. Turning it on needs the live eval and the team's OK.

## Anti-goals (a failure even if it works)

- A patient-visible sentence that skipped the validators or the paper-support check.
- A Tier 2 question split so that the care-team line is lost, doubled or not first.
- A Tier 1 question reaching the planner.
- The planner adding facts, dropping a symptom, or answering anything itself.
- One failing part hiding an answered part, or an answered part hiding that another part failed.

## Constraints

- ADR-0063 is Proposed and `SPECIALIST_AGENTS` is off. The orchestrator needs it on:
  `ORCHESTRATOR=1` with `SPECIALIST_AGENTS=0` behaves as if `ORCHESTRATOR` were off, with a startup
  warning.
- Limits from CLAUDE.md section 4: at most 6 tool calls per question, depth 1, 30-second agent
  timeout, 40-second deadline for all model calls in one question (ADR-0058). Specialists still
  cannot call agents.
- Visible answer about 40 words (section 6).
- Prompts are versioned files (aftercare-prompt-change skill). The planner prompt is new.
- Real-model eval spending cap: $2 in total (user's limit).
- Synthetic data only. Traces and QALog hold no patient text (ADR-0031, ADR-0064).
- Only `app/llm.py` imports the SDK. The LangGraph question graph stays the fixed pipeline.

## Approaches

- **A. Planner plus parallel specialist runs, merged by code (chosen by the user).** The router node
  becomes a planner returning 1–3 parts. Each part reuses the specialist loop unchanged. Code merges.
  Trade-off: more model calls per multi-part question (one specialist run and one paper-support
  check per part), so cost and time grow with parts; but every sentence is checked the same way as
  today and a one-part plan is today's path.
- **B. An orchestrator agent with "call_medication_agent"-style tools.** A main model calls
  specialists as tools and writes the merged reply itself. Closer to the CLAUDE.md table, but the
  merged wording is model text written after the specialists' checks, so it needs a second
  validation pass, and its tool-call loop eats the 6-call budget. Rejected: it adds an unchecked
  writing step.
- **C. Keep one route, add a "split" prompt rule to the specialist.** Cheapest, but a single agent
  with one tool set cannot cite the schedule page and the papers' purpose correctly at once, and the
  40-word limit still bites. Rejected: does not fix the problem.

## Design (decided by the user)

- Approach A: planner, parts through the existing specialist path, concurrent, code merge, care-team
  line first if needed, no sentence skips the checks.

## Design (my calls, open to correction)

1. **Switch.** `ORCHESTRATOR` in `app/config.py` (`orchestrator: bool = False`). Read only where the
   router node is built. Off: the existing router node runs as today.
2. **Where it sits.** Only the `router` node changes. Everything before it (gate, context, code
   paths) is untouched. With the switch on, the router node calls the planner instead of the router.
3. **Planner output.** A new Pydantic schema:
   `Plan(parts: list[PlanPart])`, `PlanPart(route, question, focus_medicine: str | None)`,
   1 ≤ len(parts) ≤ 3 (more than 3: keep the first 3 and record `PLAN_TRUNCATED`).
   The prompt is `prompts/planner_system_prompt_v1.txt`, recorded in `PROMPT_LOG.md`.
4. **Planner rules enforced in code, not trusted to the model.**
   - Planner error or an invalid plan: fall back to today's router call (and its MEDICINE default).
   - Tier 2: never split. The whole question goes to MEDICINE as today, so the care-team line comes
     once and first.
   - A part's question may not drop the original question: each part's agent gets the part question
     **and** the original question as context ("This is part 2 of the patient's question: …"),
     so a rewrite cannot lose a symptom or add facts the patient did not say.
   - Each part's focus medicine passes through `known_medicine` (confirmed profile only).
   - Two parts with the same route and focus are merged into one part.
4a. **Which words the code checks read (my call, after the builder check; revised while
   planning).** Inside a part, every check reads the part question, so a list part still gets
   ADR-0061's code-written list and a purpose part gets the purpose check, while a follow-up-visit
   part is not wrongly held to a purpose rule. `preferred_reader_name` reads the original question.
   So that a rewording can never switch a check off, code rejects a plan (and falls back to today's
   single router) when the original question asks what a medicine is for (`PURPOSE` in
   `app/qa/excerpts.py`) but no part does, or when a confirmed medicine named in the original is
   named in no part.
4b. **Code paths per part (my call).** Before a part goes to an agent, it goes through the same
   code-written paths a whole question would: the FDA/papers purpose reply (ADR-0048) and the list
   reply (ADR-0061). So "What is furosemide for, and when is my follow-up?" gives the same purpose
   reply as asking the first half alone. The asking-which-medicine reply (clarify reference) also
   runs per part. Only the safety gate's own replies (emergency, document changes, abbreviation
   key) and the history-gap reply stay before the planner. So the planner runs right after the
   context step: two or three parts go to the parts runner; a one-part plan, a planner error or a
   rejected plan carries on along today's exact path (revised while building, PR 2).
5. **Running parts.** A one-part plan continues through the existing graph nodes exactly as now.
   A plan with 2–3 parts goes to a new `parts` node that runs one sub-graph per part (the existing
   agent → tools → validators → retry/fallback/finalize nodes, built once and invoked per part) in a
   thread pool, each with its own messages, SourceBook, attempts and outcome. All parts share the
   question's start time, so the 30-second agent timeout and 40-second model deadline cover the
   whole question, not each part.
6. **Tool-call limit.** The 6-call limit stays per question: the parts share one counter (a
   thread-safe counter in the deps). A part that hits it ends in its own fallback.
7. **Per-part outcome.** Each part ends as today: answered (model answer released, code list or
   verified excerpt), redirect (SCHEDULE without specialists — not reachable, since the switch needs
   specialists), out_of_scope (fixed line) or fallback (safe line).
8. **Merge, in plan order (code only).**
   - Care-team line first, once, if any part's validation or tier says the care team is needed.
     (Tier 2 is not split, so in practice this comes from a part whose own reply led with it; the
     merge strips repeated care-team lines from later parts.)
   - Each part's visible reply, separated by a blank line.
   - Several fallback parts collapse into one safe fallback line at the end, so the line is not
     repeated. Repeated fixed lines (schedule-page line, out-of-scope line) appear once.
   - Citations and evidence: union in order, de-duplicated by ID (paper IDs are stable index IDs,
     so they do not clash between parts).
   - Follow-up buttons: from code, using the first answered part's focus medicine, as today.
9. **Overall outcome and logging.** `answered` if any part is answered, else `fallback` (or
   `out_of_scope` if every part is). `task` = the single route, or `MULTI:<routes>` for 2–3 parts. `QALog.task`
   holds `MULTI:` plus the part routes (such as `MULTI:LABEL_PURPOSE+SUMMARY`), so no new column
   is needed; per-part outcomes are in the traces. Trace steps are named
   `part1:agent`, `part2:validators` and so on, plus `planner`.
10. **Word limit (decided by the user, 2026-12-09).** Each part keeps its own 40-word check. The
    merged reply may be up to about 120 words (3 parts × 40). Code adds a check on the merged reply
    (at most 3 × `max_answer_words`). This changes CLAUDE.md section 6, so the new ADR records it and
    CLAUDE.md is updated in the same PR; it still needs the team's OK there.
11. **Memory.** Session memory stores the merged reply and the first answered part's focus medicine.
12. **Tier 1 inside a part's answer.** If any part's model reply is the Tier 1 text (the model's
    own safety check), the whole reply becomes the Tier 1 text alone, outcome `emergency`, as today.

## Tests and evidence

- Unit tests with a fake LLM keyed by message content (parts run in parallel, so order-based fakes
  do not work): one-part plan equals today's result; two parts answered; one answered and one
  fallback; Tier 2 not split; planner error falls back to router; more than 3 parts truncated; shared
  tool-call limit; switch off unchanged; switch on without specialists ignored; Tier 1 text in a part.
- Two-patient leak test still passes (parts use the same per-patient tools).
- Eval budget (approved by the user, 2026-12-09): one combined real-model run that also counts as
  ADR-0063's live evaluation, each case once rather than three times, stopping before the $2 total
  limit is passed (about $0.33 is already recorded in `tests/eval/results/assignment5/spending.json`).
- Eval: new multi-part cases in `tests/eval/eval_cases.json` (at least 6, across P1–P3), run 3 times
  with the real model, within the $2 cap, plus the existing cases with the switch on to show no
  regression and no over-escalation.
- `aftercare-safety-review` table in the PR. New ADR (Proposed) for the orchestrator. CLAUDE.md
  section 4 updated. Assignment 5 baseline fingerprint bumped.

## Left to the builder

- Exact thread-pool shape and how the sub-graph is built for reuse.
- Planner prompt wording (must follow the router v2 rules: never answer, never add facts).
- Exact text of the part context line.
- How the per-part trace prefix is threaded through `traced_node`.
