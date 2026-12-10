# ADR-0063: Summary and schedule agents, behind a switch until their live evaluation

- **Status:** Proposed (built behind `SPECIALIST_AGENTS`, which is off; live evaluation run once on 2026-12-10 with ADR-0065's orchestrator, see `docs/assignment6/orchestrator-eval.md`; awaiting the team's review)
- **Date:** 2026-12-03
- **Deciders:** Tirth, drafted with Claude; needs the team's review
- **Supersedes:** none (extends ADR-0044, which kept one medication agent "for now")

## Context

CLAUDE.md section 4 describes an orchestrator with medication, schedule and summary agents. ADR-0044
built the router and the medication agent only: a SCHEDULE question gets a fixed pointer to the
Schedule page, and follow-up visits, instructions, diet and warning signs go to the medication
agent, whose prompt is written for medicines. The team asked for the other agents so the final eval
can cover these questions (for example P1-U1, P2-T6 and TRAP-2 for the summary agent, S3 and T4 for
schedule timing). The last gate before release accepts only verified original paper passages
(ADR-0059, ADR-0061), and changing it is a safety decision the team has not made.

## Decision

Add a summary agent and a schedule agent to the question graph, each with its own prompt and its own
read-only tools, behind one switch that is off by default until the real-model eval runs.

- **Router v2** (`prompts/router_system_prompt_v2.txt`) adds a SUMMARY route: follow-up visits, care
  instructions, food and drink limits, warning signs, pending tests. SCHEDULE now also covers "when do
  I take X". A question that mixes these routes goes to MEDICINE, since there is no orchestrator yet.
- **Summary agent** (`prompts/summary_agent_system_prompt_v1.txt`): tools `search_patient_document`
  and `get_confirmed_medicines`.
- **Schedule agent** (`prompts/schedule_agent_system_prompt_v1.txt`): tools
  `read_original_medicine_entries`, `search_patient_document` and `get_schedule`. It states only the
  papers' own timing words, cited `[D#]`. It never states a reminder time, because those are the
  patient's own choices and not in the papers. Instead, code adds the fixed line "Your reminder times
  are on your Schedule page…" after its answer (never after the 911 words).
- **Unchanged:** the safety gate runs first and Tier 1 reaches no agent; a Tier 2 symptom always goes
  to the medication agent; every agent's answer passes the same validators, paper-support check,
  last gate, tool-call limit, time limit and safe fallback. No safety code, no `SAFE_REPLIES` and no
  validator was changed. Both prompts start from answer v11 and keep all of its rules.
- **The switch:** `SPECIALIST_AGENTS=1` with `ROUTER_PROMPT_VERSION=v2` turns the agents on. With it
  off, the graph behaves exactly as before (a SUMMARY route from router v2 goes to the medication
  agent, and SCHEDULE gets the fixed reply).

## Alternatives considered

- **Let the schedule agent cite the schedule (`[S#]`):** needs the last gate changed to accept a
  non-paper source, which is a safety decision still open. The fixed line gives the patient the same
  pointer without it.
- **Build the orchestrator now:** splitting a two-part question and merging the replies is the
  largest piece of work, and the router already handles single-topic questions. Left for later.
- **Turn the agents on now:** the prompt-change procedure requires a before/after eval first. The
  team has put the paid runs on hold for a few days.

## Consequences

- Before turning the switch on: run the full-path eval with and without it (3 runs per case), with
  100% Tier 1 recall, no unsupported claims and no new over-escalation, and record the numbers in
  `prompts/PROMPT_LOG.md`.
- A summary or schedule answer can still end in the safe fallback if the papers' passages do not
  support it; the eval will show how often.
- The orchestrator, and term definitions (`[T#]`, "What does 20 mEq mean?"), remain to do.
- `QALog.task` can now also be SUMMARY.
