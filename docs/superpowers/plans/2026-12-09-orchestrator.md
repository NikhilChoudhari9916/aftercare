# Orchestrator for multi-part questions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Behind an `ORCHESTRATOR` switch, a planner splits one Ask question into 1–3 parts, each
part is answered by the existing code paths or specialist loop with every check unchanged, and code
merges the parts.

**Architecture:** Two pure modules (`app/agents/plan.py` cleans the planner's plan;
`app/agents/merge.py` joins part results) plus changes to `app/agents/question_graph.py`: the
`router` node calls the planner when the switch is on; a 2–3 part plan goes to a new `parts` node
that runs one *part graph* per part in a thread pool. A part graph is the same nodes as today,
entered after the gate and context, with the route already chosen.

**Tech Stack:** Python 3.12, LangGraph, Pydantic v2, pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-09-orchestrator-design.md`

## Global Constraints

- Switch: `orchestrator: bool = False` in `app/config.py` (env `ORCHESTRATOR`). Active only when
  `specialist_agents` is also on; otherwise behaviour is exactly today's.
- 1 ≤ parts ≤ 3 (`max_plan_parts = 3`); extra parts are dropped and `PLAN_TRUNCATED` is added to
  `failed_checks`.
- Tier 2 (`Tier.CARE_TEAM`) is never split. Tier 1 never reaches the planner.
- Limits per **question**, shared by all parts: 6 tool calls (`max_tool_calls`), 30 s agent
  timeout from the question's `started`, 40 s model deadline (existing `DeadlineLLM`).
- Each part keeps the 40-word check (`max_answer_words = 45`); the merged reply's model-written
  words may total at most `3 * max_answer_words`, else the whole reply is the safe fallback.
- No change to `app/safety/`, `app/qa/validators.py`, `data/red_flags.yaml`, the answer prompts
  v11, summary v1, schedule v1, or router v1/v2.
- Planner prompt: new file `prompts/planner_system_prompt_v1.txt`, setting
  `planner_prompt_version = "v1"`, `planner_max_tokens = 600`; recorded in `prompts/PROMPT_LOG.md`
  following the `aftercare-prompt-change` skill.
- No patient text in logs, `QALog` or trace step names (ADR-0031, ADR-0064).
- `QALog.task` for a multi-part answer: `"MULTI:" + "+".join(part routes)`.
- Only `app/llm.py` imports `anthropic`. No new dependency.
- After any `app/`, `ui/` or `tests/` change, bump the Assignment 5 baseline fingerprint
  (`/private/tmp/claude-501/s/100840319430/scratchpad/bump_baseline.py`) and run
  `scripts/check_eval_baseline.py` as in earlier PRs.
- Real-model eval: one run, each case once, `--budget` so the total recorded spend stays under $2
  (about $0.33 already in `tests/eval/results/assignment5/spending.json`). **Stop and ask the user
  before starting it.**
- Never push or open a PR unless the user asks.

## Review Focus

1. Two parts that both need the database at once (a list part and an agent part): no
   `SQLite objects created in a thread` error, no half-read results → Task 3 test
   `test_parts_share_the_database_safely`.
2. The planner returns the same part twice or a part naming a medicine not in the profile → merged
   to one part; unknown focus dropped → Task 1 tests.
3. One part's model call raises `LLMError` while another answers → the answered part is shown, the
   failed part becomes one fallback line at the end → Task 3 test
   `test_one_part_fails_the_other_is_still_shown`.
4. Both parts' replies begin with the care-team line → it appears once, first → Task 2 test.
5. A trace from a multi-part question: step names are `planner`, `part1:agent`, `part2:tools` …
   and hold no patient words; steps recorded inside worker threads are not lost → Task 3 test
   `test_part_steps_are_traced_with_a_prefix`.

---

## PR 1: plan and merge (pure code, nothing wired)

### Task 1: Settings and the planner's plan

**Files:**
- Modify: `app/config.py` (add `orchestrator`, `planner_prompt_version`, `planner_max_tokens`,
  `max_plan_parts`)
- Create: `app/agents/plan.py`
- Test: `tests/agents/test_plan.py`

**Interfaces:**
- Produces:
  - `class PlanPart(BaseModel)`: `route: Literal["MEDICINE", "SCHEDULE", "SUMMARY", "OUT_OF_SCOPE"]`,
    `question: str`, `focus_medicine: str | None = None`
  - `class Plan(BaseModel)`: `parts: list[PlanPart]` (min_length 1)
  - `@dataclass(frozen=True) class CleanPlan`: `parts: list[PlanPart]`, `truncated: bool`
  - `clean_plan(plan: Plan, *, profile: ConfirmedProfile, question: str, tier: Tier, max_parts: int) -> CleanPlan | None`
    — `None` means "reject; use today's router".
  - `orchestrator_on(settings: Settings) -> bool` = `settings.orchestrator and settings.specialist_agents`

- [ ] **Step 1: Write the failing tests** in `tests/agents/test_plan.py` (use the Patient 1
  profile helper from `tests/agents/test_question_graph.py`):
  - `test_more_than_three_parts_keeps_the_first_three` → 4 parts in, 3 out, `truncated is True`.
  - `test_same_route_and_focus_are_merged_into_one_part` → two `MEDICINE`/`furosemide` parts → 1.
  - `test_unknown_focus_medicine_is_dropped` → focus `"aspirin"` (not in profile) → `None`.
  - `test_tier2_is_never_split` → 2 parts, `tier=Tier.CARE_TEAM` → one `MEDICINE` part whose
    `question` is the original question.
  - `test_plan_rejected_when_purpose_is_dropped` → original "What is furosemide for and when is my
    visit?", parts "furosemide dose?" + "when is my visit?" → `None`.
  - `test_plan_rejected_when_a_named_medicine_is_dropped` → original names furosemide and
    metoprolol, parts name only furosemide → `None`.
  - `test_orchestrator_needs_specialist_agents` → `orchestrator_on` False unless both are True.
- [ ] **Step 2: Run** `.venv/bin/pytest tests/agents/test_plan.py -v` — Expected: FAIL (ImportError).
- [ ] **Step 3: Implement** in `app/agents/plan.py`. Medicine check uses
  `named_medicines` (`app/qa/references.py`) and `known_medicine` (move it from
  `question_graph.py` into `plan.py` and import it back, so there is one copy). Purpose check uses
  `PURPOSE` from `app/qa/excerpts.py`. Order of rules: Tier 2 → truncate → known focus → merge
  duplicates → purpose/medicine coverage.
- [ ] **Step 4: Run** the same command — Expected: PASS. Then `.venv/bin/pytest tests/agents -q`
  — Expected: all pass.
- [ ] **Step 5: Commit** `feat(orchestrator): planner plan schema and code checks`.

### Task 2: Merging part results

**Files:**
- Create: `app/agents/merge.py`
- Test: `tests/agents/test_merge.py`

**Interfaces:**
- Consumes: `care_team_lead(profile)` (`app/qa/care_lead.py`), `TIER1_MESSAGE`,
  `SCHEDULE_REPLY`/`OUT_OF_SCOPE_REPLY` (`question_graph.py` — move both constants to
  `app/agents/replies.py` to avoid a circular import, re-export from `question_graph`),
  `_fallback_reply` logic (move as `fallback_reply(profile, tier)` into `replies.py` too).
- Produces:
  - `@dataclass(frozen=True) class PartResult`: `route: str`, `outcome: str`, `reply: str`,
    `cited: list[str]`, `evidence: list[Evidence]`, `failed_checks: list[str]`,
    `tool_names: list[str]`, `focus_medicine: str | None`
  - `@dataclass(frozen=True) class Merged`: `reply: str`, `outcome: str`, `cited: list[str]`,
    `evidence: list[Evidence]`, `failed_checks: list[str]`, `tool_names: list[str]`,
    `focus_medicine: str | None`
  - `merge_parts(parts: list[PartResult], *, profile: ConfirmedProfile, tier: Tier, max_words: int) -> Merged`

- [ ] **Step 1: Write the failing tests** in `tests/agents/test_merge.py`:
  - `test_two_answers_in_plan_order` → reply == `a.reply + "\n\n" + b.reply`, outcome `answered`.
  - `test_care_team_line_once_and_first` → both replies start with `care_team_lead(p)` → reply
    starts with it and `reply.count(care_team_lead(p)) == 1`.
  - `test_fallback_parts_collapse_to_one_line_at_the_end` → [fallback, answered, fallback] →
    answered text first, then exactly one `fallback_reply(p, Tier.GENERAL)`.
  - `test_all_fallback_is_fallback` → outcome `fallback`, reply is one fallback line.
  - `test_all_out_of_scope_is_out_of_scope` → outcome `out_of_scope`, one `OUT_OF_SCOPE_REPLY`.
  - `test_fixed_lines_appear_once` → two parts both ending with `SCHEDULE_REPLY` → count 1.
  - `test_any_emergency_part_makes_the_whole_reply_911` → reply == `TIER1_MESSAGE`, outcome
    `emergency`, `cited == []`.
  - `test_citations_union_in_order_without_duplicates` → `["D1","D4"]` + `["D4","D2"]` →
    `["D1","D4","D2"]`; evidence de-duplicated by `id`.
  - `test_too_many_words_gives_the_safe_fallback` → three 50-word answers with `max_words=45` →
    outcome `fallback`, `"MERGED_TOO_LONG"` in `failed_checks`.
  - `test_focus_is_the_first_answered_parts_focus`.
- [ ] **Step 2: Run** `.venv/bin/pytest tests/agents/test_merge.py -v` — Expected: FAIL (ImportError).
- [ ] **Step 3: Implement** `merge_parts`. Word count: count words of each answered part's reply
  after removing the care-team line and fixed lines (`len(text.split())`); limit
  `3 * max_words`. Fixed lines are matched as whole paragraphs (split on `"\n\n"`).
- [ ] **Step 4: Run** the test file, then `.venv/bin/pytest -q -x` — Expected: all pass.
- [ ] **Step 5:** `.venv/bin/ruff check . && .venv/bin/ruff format --check .`; bump the baseline;
  commit `feat(orchestrator): merge part answers in code`.

**PR 1 end:** fresh reviewer on the branch diff; then stop for the user's push/PR request.

---

## PR 2: wire the planner and run parts

### Task 3: Planner node, part graph and the `parts` node

**Files:**
- Modify: `app/agents/question_graph.py`
- Create: `tests/agents/keyed_llm.py` (test helper), `tests/agents/test_orchestrator.py`

**Interfaces:**
- Consumes: Task 1 (`Plan`, `clean_plan`, `orchestrator_on`), Task 2 (`PartResult`,
  `merge_parts`).
- Produces:
  - `QuestionDeps.planner_prompt: str = ""`
  - `QuestionState` new keys: `preset_route: str | None`, `plan: list[PlanPart]`,
    `budget: ToolBudget`, `original_question: str`
  - `class ToolBudget` (in `plan.py`): `__init__(self, limit: int)`, `take(self, n: int) -> bool`
    (thread-safe; False when `used + n > limit`)
  - `build_question_graph(deps, *, part_prefix: str | None = None)` — `None` builds today's graph;
    a string builds a part graph whose node trace names start with that prefix (`"part1:"`).
  - `KeyedLLM(routes: dict[str, Route|Plan], replies: dict[str, list[LLMResponse]])` in
    `tests/agents/keyed_llm.py`: picks the scripted answer by a key found in the user message /
    first user turn, thread-safe, records calls.

Behaviour to build:
- `router` node: if `orchestrator_on(settings)` and tier is not Tier 2, call
  `deps.llm.extract(model=settings.model_fast, system=deps.planner_prompt, user=_router_message(...), schema=Plan, max_tokens=settings.planner_max_tokens)`
  inside `trace_step("planner")`. `LLMError` or `clean_plan(...) is None` → run today's router
  call. One part → continue exactly as today with `route = part.route` (question text stays the
  resolved original). Two or three → return `{"plan": parts, "route": "MULTI"}`; `after_router`
  sends `"MULTI"` to `"parts"`.
- Part graph: `START → part_start → (after_context's choice among label_purpose, paper_list,
  clarify_reference, router)`; `router` sees `preset_route` and makes no model call. In model
  release mode, a part whose question is a plain list question goes through `paper_list` too
  (ADR-0061's code list); a whole question keeps today's rule.
- `parts` node: for part *n*, invoke `build_question_graph(deps, part_prefix=f"part{n}:")` with
  state `{question: part.question, original_question: state["question"], preset_route, tier,
  gate, started: state["started"], budget, sources: SourceBook(), attempts: 0, failed_checks: [],
  tool_names: [], focus_medicine: part.focus_medicine}`. Run parts in a
  `ThreadPoolExecutor(max_workers=len(parts))`, each submitted via
  `contextvars.copy_context().run` so traces and usage reach the request. Any exception in a
  part → that part is `PartResult(outcome="fallback", …)`. Merge with `merge_parts`, set
  `route = "MULTI:" + "+".join(part routes)`, follow-ups from `choose_followups` with the merged
  focus (none if outcome is not `answered`). The combined `SourceBook` for `_citations` is the
  union of the parts' books.
- Database safety: one `threading.Lock` per question (`deps`-level, created in `parts`). In a part
  graph every node except `agent` and `validators` runs while holding it (wrap in
  `traced_node`'s callable). Model calls stay outside the lock so parts overlap.
- `tools` node: when `state.get("budget")` is set, use `budget.take(len(calls))` instead of the
  per-state count; the whole-question graph creates `ToolBudget(settings.max_tool_calls)` in
  `load_context` so one-part and multi-part questions share one rule.
- `preferred_reader_name(state.get("original_question") or state["question"])` in `validators`.

- [ ] **Step 1: Write the failing tests** in `tests/agents/test_orchestrator.py`, using
  `KeyedLLM` and `specialist_deps(..., orchestrator=True)`:
  - `test_switch_off_never_calls_the_planner` (orchestrator False) → no call with `schema=Plan`.
  - `test_switch_on_without_specialists_never_calls_the_planner`.
  - `test_one_part_plan_matches_todays_result` → same `reply`, `task`, `citations` as the same
    question with the switch off.
  - `test_two_parts_are_both_answered` → MEDICINE ("furosemide") + SUMMARY ("visit") →
    outcome `answered`, both answers in order, `task == "MULTI:MEDICINE+SUMMARY"`,
    citations `["D1", "D4"]`.
  - `test_purpose_part_uses_the_code_written_reply` → part "What is furosemide for?" gives the same
    text as `run_question` on that question alone; no agent call for that part.
  - `test_list_part_gets_the_code_list_when_the_model_leaves_one_out`.
  - `test_one_part_fails_the_other_is_still_shown` → part 2 agent raises `LLMError` → part 1
    answer then one fallback line; outcome `answered`.
  - `test_tier2_question_is_not_split` → `tier=Tier.CARE_TEAM`, planner never called, reply leads
    with the care-team line once.
  - `test_planner_error_uses_the_router` → planner raises `LLMError`; router scripted → today's
    result.
  - `test_rejected_plan_uses_the_router` → plan drops the purpose words.
  - `test_parts_share_one_tool_budget` → each part asks for 4 tool calls → the second to ask hits
    `tool_limit` and becomes a fallback part.
  - `test_parts_share_the_question_timeout` → clock past `agent_timeout_seconds` → both parts
    fallback.
  - `test_a_911_reply_in_a_part_makes_the_whole_reply_911`.
  - `test_parts_share_the_database_safely` → two parts with real `ToolContext` on the test
    database (`make_deps` default) run with `max_workers=2`; no exception, both answered.
  - `test_part_steps_are_traced_with_a_prefix` → with a `TraceBuffer` set, step names include
    `planner`, `part1:agent`, `part2:validators`; none contains the question text.
- [ ] **Step 2: Run** `.venv/bin/pytest tests/agents/test_orchestrator.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** the behaviour above in `question_graph.py`. Keep `_result` working
  for a multi-part state (it already reads `reply`, `cited`, `outcome`, `route`).
- [ ] **Step 4: Run** the test file, then the whole suite
  `.venv/bin/pytest -q > /private/tmp/claude-501/s/100840319430/scratchpad/suite.txt; tail -3 …`
  — Expected: all pass (2,355 + new).
- [ ] **Step 5:** ruff; bump the baseline; commit `feat(orchestrator): planner and parallel parts behind ORCHESTRATOR`.

### Task 4: Planner prompt and app wiring

**Files:**
- Create: `prompts/planner_system_prompt_v1.txt`
- Modify: `prompts/PROMPT_LOG.md`, `app/qa/routes.py` (load the planner prompt into
  `QuestionDeps` only when `orchestrator_on(settings)`), `app/main.py` (one startup warning when
  `ORCHESTRATOR=1` without `SPECIALIST_AGENTS=1`), `tests/eval/full_path.py` (`_deps` passes the
  planner prompt the same way), `.env.example` (`ORCHESTRATOR=0`)
- Test: `tests/qa/test_prompts.py` (planner prompt file loads and names the four routes),
  `tests/qa/test_ask_api.py` (one test: switch on, a two-part question through `/ask` stores
  `QALog.task` starting `MULTI:` and no patient text), `tests/test_config.py` or nearest
  (warning logged).

- [ ] **Step 1:** Invoke the `aftercare-prompt-change` skill and follow it. The prompt reuses
  router v2's rules (never answer, never add facts, Tier rules) and adds: split only when the
  question asks for separate things; at most 3 parts; each part's `question` repeats the patient's
  own words for that part, including any medicine names and "what is it for" wording.
- [ ] **Step 2:** Write the failing tests above; run them — Expected: FAIL.
- [ ] **Step 3:** Implement the wiring.
- [ ] **Step 4:** Run the tests, then the whole suite — Expected: all pass.
- [ ] **Step 5:** Run the `aftercare-safety-review` skill against the PR 2 diff and save its
  table for the PR description. Any FAIL stops the work.
- [ ] **Step 6:** ruff; bump the baseline; commit `feat(orchestrator): planner prompt v1 and app wiring`.

**PR 2 end:** fresh reviewer; then stop for the user's push/PR request.

---

## PR 3: decision record, eval cases and the live run

### Task 5: ADR, CLAUDE.md and eval cases

**Files:**
- Create: `docs/decisions/0065-orchestrator-for-multi-part-questions.md` (Status: Proposed; records
  the 120-word merged limit, which changes CLAUDE.md section 6, and that the live run also counts
  as ADR-0063's evaluation)
- Modify: `docs/decisions/README.md`, `CLAUDE.md` (sections 4 and 6), `docs/handoff.md`,
  `tests/eval/eval_cases.json` (6 new cases `M1`–`M6`: two per patient P1–P3, covering
  purpose+visit, medicine+schedule, list+diet, a part out of scope, a Tier 2 question with two
  asks that must not split, and a repeated part)
- Test: `tests/qa/test_run_eval.py` / `tests/eval` loader tests still pass with the new cases.

- [ ] **Step 1:** Write the new cases (expected action, required facts, forbidden patterns, as the
  existing cases do). Run `.venv/bin/python -m tests.eval.full_path --dry-run` with
  `ORCHESTRATOR=1 SPECIALIST_AGENTS=1 ROUTER_PROMPT_VERSION=v2` — Expected: a plan listing all
  cases and an estimated cost.
- [ ] **Step 2:** Write the ADR and the doc changes.
- [ ] **Step 3:** Whole suite, ruff, baseline bump; commit `docs(orchestrator): ADR-0065 and multi-part eval cases`.
- [ ] **Step 4: STOP.** Show the user the dry-run estimate and the remaining budget; start the
  live run only on their yes.

### Task 6: Live run and report (after the user's yes)

- [ ] **Step 1:** Run the full-path eval once per case with `--runs 1` and `--budget` set to
  `2.00 − recorded spend`, switches on as in Task 5. Record spend in `spending.json`.
- [ ] **Step 2:** Write `docs/assignment6/orchestrator-eval.md`: per-case action, facts, fallbacks,
  over-escalation, Tier 1 recall, cost. Compare with the switch-off results already recorded.
- [ ] **Step 3:** Update ADR-0065 and `prompts/PROMPT_LOG.md` with the measured result (status
  stays Proposed until the team agrees). Commit `docs(orchestrator): live evaluation results`.

**PR 3 end:** fresh reviewer; stop for the user's push/PR request.
