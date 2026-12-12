# ADR-0074: The specialist agents and the orchestrator are on by default

- **Status:** Accepted (user-directed 2026-12-12; team review pending)
- **Date:** 2026-12-12
- **Deciders:** Nikhil (project owner's instruction)
- **Supersedes:** the "off" switch defaults in ADR-0063 and ADR-0065 (their designs are unchanged)

## Context

ADR-0063 (summary and schedule agents) and ADR-0065 (the orchestrator that splits a message into
parts) were built behind two switches, `SPECIALIST_AGENTS` and `ORCHESTRATOR`, both off until the
team reviewed the 2026-12-10 live run (`docs/assignment6/orchestrator-eval.md`). With them off,
every question went router → medication agent, and the orchestrator and two of the three
specialist agents never ran.

On 2026-12-12 the user decided that the agentic design is the project: the orchestrator and the
specialist agents are switched on by default and stay on, and every later change is designed
around them running.

## Decision

`specialist_agents` and `orchestrator` default to `True` in `app/config.py`, and the router
prompt defaults to v4 (v2's SUMMARY and SCHEDULE routes plus ADR-0070's reading; v3 knew only
the medication agent). Nothing else changes:
- the planner reads every question that is not Tier 2. One part keeps the normal path with the
  planner's reading; two or three parts run as parts and code merges them (ADR-0065);
- a planner error, or a plan that code rejects, still falls back to the router;
- the safety gate, the validators, the last gate, the limits and the fallbacks are unchanged.
  Tier 1 still skips everything, and Tier 2 is never split.

The switches still exist so a developer can compare the two paths in an eval. New features are
built and tested with them on.

## Alternatives considered

- **Keep them off until a full three-run live eval.** Not possible at the moment (no API
  credits), and the user does not want the core design hidden behind a switch.
- **Turn on only the specialist agents.** Leaves multi-part messages to a single agent, which is
  what ADR-0065 was built to fix.

## Consequences

- Every non-Tier-2 question makes one more fast-model call (the planner). The cost is small (one
  Haiku call), and it is counted in `LLMUsage` like any other call (ADR-0055).
- **Known regressions from the 2026-12-10 run now ship.** Two cases there were worse with the
  agents on:
  - P2-T4: the planner split a question the old path answered cleanly, and both parts fell back
    to excerpts;
  - P1-U1: the summary agent left out "there is no exact date".
  These should be fixed with the agents on, not by turning them off.
- No live evaluation of this default has run since then. Run
  `python -m tests.eval.run_eval --full-path` (including `tests/eval/multi_part_cases.json`) on
  Haiku when credits are back.
- A `.env` that sets `SPECIALIST_AGENTS=0` or `ORCHESTRATOR=0` still overrides the default; remove
  those lines.
- Tests: the test fake gives the planner the router's documented fallback when a test scripts
  only a router reply (`tests/fakes.py`). Planner tests queue a `Plan`, and the default-path trace
  test now runs through a one-part plan.
