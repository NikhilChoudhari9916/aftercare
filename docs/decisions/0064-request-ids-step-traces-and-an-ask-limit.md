# ADR-0064: Request IDs, step traces with no patient text, and a limit on simultaneous questions

- **Status:** Proposed (request IDs and step traces merged in #81 and #82; the Ask limit is built in PR 3 and is merged only after the team's OK, because its reply is safety-related)
- **Date:** 2026-12-09
- **Deciders:** Tirth (orchestration and reliability in the Assignment 6 work plan), drafted with Claude; needs Rekha's and Nikhil's review
- **Supersedes:** none (extends ADR-0055's usage counting and ADR-0058's deadlines and upload queue)

## Context

Assignment 6 asks for reliability evidence: a working pipeline, trace examples, latency, concurrency
and failure numbers, and how queues and worker limits handle more requests. Rekha's metrics and
Nikhil's deployment need the same records. AfterCare had no request ID, so a question's `QALog` row,
its `LLMUsage` rows and the UI call could not be tied together; `QALog` kept only the total and gate
times, so a slow or failed step could not be found; the plain-code pages kept no timing; and Ask had no
limit on simultaneous questions, while uploads already had one (ADR-0058).

## Decision

Add a **workflow coordinator** that records and limits the existing workflows. It does not split or
merge questions; that orchestrator stays future work (ADR-0063).

- **Request ID:** every backend request except `/health` gets an ID. The UI sends a new one per call as
  `X-Request-ID`; the backend keeps it only if it is 32 lowercase hex characters and unused, and
  returns it. A trace's patient ID is set only after the access check passes. Background work is
  filed under the request that started it.
- **Two new tables, `RequestTrace` and `TraceStep`,** in the existing database. Every field is an ID, a
  fixed name, a number, a time or a category; no patient text, and an exception is stored only as one
  of ten fixed categories. Field list: `docs/assignment6/trace-fields.md`. Steps are buffered per
  request and written in one commit by a separate session; a failed write is logged by type only and
  never fails the request.
- **Deletion and retention:** trace rows are deleted with the patient (ADR-0062). Rows with no patient
  are deleted after `TRACE_RETENTION_DAYS` (30).
- **Ask limit (needs the team's OK):** at most `MAX_CONCURRENT_QUESTIONS` (8) questions at once. The
  keyword emergency rules run first, so a keyword emergency always gets the fixed 911 words. A refused
  question has not had the model safety check, so it is treated as Tier 2 (CLAUDE.md section 5): HTTP
  503 whose reply leads with the care team's name and number, then "AfterCare is answering many
  questions right now. Please try again in a minute. If this could be an emergency, call 911." No
  model call is made for it.

## Alternatives considered

- **One JSON line per step in a log file:** least code, but the metrics would have to parse files,
  patient deletion would not reach them, and a hosted server can lose them on restart.
- **OpenTelemetry:** the industry standard, but a new dependency and probably a separate collector
  service; too heavy for this project.
- **Columns on `QALog`/`LLMUsage`:** `create_all` cannot add columns to an existing database.
- **Splitting multi-part questions (the orchestrator in CLAUDE.md):** more to show, but it needs the
  unevaluated summary and schedule agents and a paid evaluation. Left for later.
- **Running the model safety check before the Ask limit:** catches more emergencies, but under load it
  makes three model calls per refused question, which defeats the limit.

## Consequences

- One small extra database write per request.
- Rekha can compute task success, latency percentiles, error/retry/fallback/busy rates and tokens per
  request with SQL; `python -m app.trace_report` prints them.
- A trace field change is a schema change: agree it in `docs/assignment6/trace-fields.md` first.
- With more than one backend process, the Ask limit is per process; a shared limit and queue would be
  needed (see `docs/assignment6/reliability-report.md`).
