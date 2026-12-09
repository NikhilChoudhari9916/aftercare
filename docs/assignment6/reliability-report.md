# Reliability report: traces, latency, concurrency and failures

**Owner:** Tirth (orchestration and reliability, Assignment 6). **Decision:** ADR-0064.
**Code:** request IDs and traces (#81, merged), step traces (#82, merged), the Ask limit (#83, **not
merged yet**: it waits for the team's OK because its reply is safety-related; ADR-0064 is still
Proposed), and this report's tools (`app/trace_report.py`, `scripts/load_test.py`, `DemoAskLLM` in
`tests/demo_llm.py`). The numbers below were measured on the branch that includes #83. Until #83 is
merged, `main` has no Ask limit.
**Field list:** [`trace-fields.md`](trace-fields.md).

## What this covers

1. A request ID and a trace for every backend request.
2. Two real trace examples.
3. Measured latency and throughput at 1, 4, 8 and 16 simultaneous questions.
4. The failure tests: what breaks, and what the patient still gets.
5. How queues, worker limits and backpressure work today, and what changes with more users.

## How to reproduce

No API key or cost: the backend runs with scripted models.

```bash
DEMO_PORT=8010 DEMO_MODEL_DELAY=0.5 python scripts/demo_backend.py   # prints "Demo database: …"
python scripts/load_test.py --base-url http://127.0.0.1:8010 --levels 1,4,8,16 --rounds 3
DATABASE_URL=sqlite:///<the printed demo.db path> python -m app.trace_report
```

`DEMO_MODEL_DELAY` is how long each scripted model call waits, standing in for the model service.
The load test refuses to run unless the server is the scripted demo backend, so it can never send
real (paid) model calls or write into your own database.
`python -m app.trace_report --since-hours 24` reports on the last day of the real database.

## Two trace examples

These were copied from the demo database (synthetic Patient 1, `DEMO_MODEL_DELAY=0.5`). IDs are
shortened. The trace holds no question, answer or document text.

**An answered question** (`219207db…`): `ask`, `POST /patients/{patient_id}/ask`, HTTP 200,
outcome `answered`, 2,668 ms.

| seq | step | status | ms | tokens in / out |
|---:|---|---|---:|---|
| 1 | `safety_rules` | ok | 0 | |
| 2 | `ask_limit` | ok | 0 | |
| 3 | `safety_gate` | ok | 513 | |
| 4–6 | `model:safety_classifier` (3 calls, in parallel) | ok | 505 each | 100 / 20 each |
| 7 | `load_context` | ok | 0 | |
| 8 | `router` | ok | 506 | |
| 9 | `model:router` | ok | 506 | 100 / 20 |
| 10 | `agent` | ok | 507 | |
| 11 | `model:agent` (asks to search) | ok | 506 | 100 / 20 |
| 12 | `tools` | ok | 42 | |
| 13 | `tool:search_patient_document` | ok | 42 | |
| 14 | `agent` | ok | 506 | |
| 15 | `model:agent` (writes the answer) | ok | 506 | 100 / 20 |
| 16 | `validators` | ok | 518 | |
| 17 | `model:support_check` | ok | 517 | 100 / 20 |
| 18 | `finalize` | ok | 0 | |

A step is numbered when it starts, so each model call or tool call comes straight after the step that
made it. The total (2.7 s) is about five model calls in a row: the classifier calls run together, then
the router, two agent calls and the support check.

**A question refused as busy** (`77039053…`): `ask`, HTTP 503, error category `busy`, 72 ms.

| seq | step | status | ms |
|---:|---|---|---:|
| 1 | `safety_rules` | ok | 0 |
| 2 | `ask_limit` | skipped | 0 |

The keyword emergency rules ran first and found nothing, so the question was refused before any model
call. The reply leads with the care team's name and number, then: "AfterCare is answering many
questions right now. Please try again in a minute. If this could be an emergency, call 911."

## Measured latency and concurrency

**Scripted fake model, local machine (Apple M3, macOS 26.3), 2026-12-09.** Each level sends that
many questions at the same moment, 3 rounds. The Ask limit is 8.

`DEMO_MODEL_DELAY=0.5` (each model call takes 0.5 s):

| simultaneous | sent | 200 | 503 busy | other errors | p50 ms | p95 ms | requests/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 3 | 3 | 0 | 0 | 2,578 | 2,588 | 0.39 |
| 4 | 12 | 12 | 0 | 0 | 2,615 | 2,646 | 1.52 |
| 8 | 24 | 24 | 0 | 0 | 2,644 | 2,661 | 3.00 |
| 16 | 48 | 24 | 24 | 0 | 87 | 2,665 | 5.96 |

`DEMO_MODEL_DELAY=2.0` (each model call takes 2 s):

| simultaneous | sent | 200 | 503 busy | other errors | p50 ms | p95 ms | requests/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 3 | 3 | 0 | 0 | 10,085 | 10,574 | 0.10 |
| 4 | 12 | 12 | 0 | 0 | 10,124 | 10,141 | 0.39 |
| 8 | 24 | 24 | 0 | 0 | 10,159 | 10,176 | 0.79 |
| 16 | 48 | 24 | 24 | 0 | 86 | 10,196 | 1.57 |

What the numbers show:

- **Up to 8 at once, a question takes as long as one question alone.** p50 grows by under 70 ms from
  1 to 8 simultaneous questions. The app's own work (rules, search, checks, database writes) adds
  about 40–100 ms; the rest is waiting for the model.
- **At 16, the limit does its job.** In every round 8 questions were answered at normal speed and 8
  were refused in under 0.1 s with the care-team-led busy reply, instead of all 16 slowing down.
  There were no other errors. (The p50 at 16 is a busy reply, because half the questions were busy.)
- **Time per question is about five model calls in a row**, so it follows the model service's speed:
  about 2.6 s at 0.5 s per call and 10.1 s at 2 s per call.
- **Requests per second at 16 counts the busy replies too.** Answered questions per second stay at
  the level-8 rate (about 3.0 at 0.5 s, 0.79 at 2 s): the limit protects speed, not capacity.
- Trace report for the 0.5 s run: 92 Ask requests (the 87 above plus 5 from a first check at levels 1
  and 4), p95 2,663 ms; 68 answered, 24 busy; retry 0%, fallback 0% (the scripted model always gives
  a valid answer). Tokens: 517 in and 104 out per Ask request, busy replies included; an answered
  question makes 7 model calls (the scripted model reports a fixed 100 / 20 per call), so 700 / 140. `job:index` failed on this machine
  because the local embedding model is not installed, so search used keywords only, as designed.

## Failure tests

`pytest tests/test_tracing_llm.py tests/qa/test_graph_traces.py tests/qa/test_ask_traces.py
tests/qa/test_ask_limit.py tests/tracing` → **49 passed** (2026-12-09). What they prove:

| Failure | What the patient gets | What the trace shows | Test |
|---|---|---|---|
| A tool raises an error | the existing safe fallback | `tool:<name>` `error`, `internal_error` | `test_a_tool_that_raises_is_recorded_and_the_question_still_ends_safely` |
| A tool reports a failure | the agent continues without it | `tool:<name>` `error`, `tool_error` | `test_a_tool_that_reports_a_failure_is_a_tool_error` |
| The answer fails a check once | one retry, then the answer | `validators` with `validation_failed`, `retry`, second `agent` with attempt 2 | `test_a_failed_check_records_retry_then_a_second_attempt` |
| The answer fails twice | the safe fallback | last step `fallback` | `test_two_failed_checks_record_fallback` |
| A model call times out | the existing fallback | `model:<purpose>` `error`, `timeout` | `test_a_timeout_records_timeout` |
| The 40-second question deadline passes | no new model call; the fallback | `model:<purpose>` `error`, `deadline` | `test_a_passed_deadline_records_deadline` |
| Ask is full | the care-team-led busy reply, no model call | `ask_limit` `skipped`, request `busy` | `test_a_second_question_while_one_runs_gets_busy` |
| Ask is full and a keyword emergency arrives | the fixed 911 words | `safety_rules`, no model steps | `test_a_keyword_emergency_still_gets_911_when_full` |
| A question errors or crashes | — | the Ask slot is returned | `test_the_slot_comes_back_after_an_error`, `…_even_if_recording_the_limit_step_fails` |
| Writing the trace fails (locked database) | the normal answer | (the trace is lost; the error type is logged) | `test_a_failed_trace_write_does_not_fail_the_request` |
| Several requests at once | each their own answer | steps never mix | `test_simultaneous_requests_do_not_mix_steps` |
| The model names a tool that does not exist | the agent continues | `tool:unknown`, never the made-up name | `test_a_tool_name_the_model_made_up_is_stored_as_unknown` |
| The patient is deleted while a job runs | — | the job's rows keep no patient ID | `test_a_job_that_finishes_after_its_patient_was_deleted_stores_no_patient_id` |

Privacy: `test_no_trace_row_contains_the_question_or_answer_words` and `test_no_text_columns` check that
traces hold no question, answer or document text.

## Queues, worker limits and backpressure

All of these are per backend process and set in `app/config.py`.

- **Uploads:** reading a PDF runs as a background job. There are 2 workers (`JOB_WORKERS`), and up to
  20 more jobs can wait (`JOB_QUEUE_LIMIT`), so at most 22 jobs are in flight. Beyond that an upload
  gets 503 "busy" at once, before anything is saved. Aide alerts and the search-index warm-up use the same queue; when it is full they are
  skipped and the patient sees no difference.
- **Ask (#83, awaiting the team's OK):** at most 8 questions at once (`MAX_CONCURRENT_QUESTIONS`). The 9th gets 503 at once with the
  care-team-led busy reply. Nothing waits in a queue: a refused patient sees the reply immediately and
  can try again. The keyword emergency rules run before the limit, so a keyword emergency always gets
  the 911 words. Why 8: the backend's thread pool has about 40 threads, and each question can take up
  to 40 seconds, so 8 leaves room for every other page.
- **Time limits:**
  - Every model call in one question shares a 40-second deadline, with no automatic retries
    (`QUESTION_DEADLINE_SECONDS`). After it passes, no new call starts.
  - The agent loop stops after 30 seconds (`AGENT_TIMEOUT_SECONDS`) or 6 tool calls (`MAX_TOOL_CALLS`).
  - The safety classifier waits at most 10 seconds for its 3 calls; if it fails, the question is
    treated as Tier 2.
- **Bounded retries:**
  - An answer that fails the checks is rewritten once with the reason; a second failure gives the
    safe fallback.
  - An extraction whose quotes do not match the PDF is retried once (`MAX_EXTRACTION_ATTEMPTS`, 2).

## What changes with more users

- **Several backend processes** (for example `uvicorn --workers 4` on Nikhil's deployment): each
  process has its own Ask limit and upload queue, so the real limit is 4 × 8 questions and 4 × 2
  workers. A shared limit and queue (for example in Redis or the database) would be needed to keep
  one total.
- **SQLite → Postgres:** trace, usage and log rows are written one at a time behind a lock, which is
  fine for one process but would limit many. Postgres removes that lock.
- **The real model service:** the numbers above measure the app, not the model. With the real service,
  time per question depends on its speed and rate limits. A rate limit returns as a model error, which
  the traces count as `model_error`.

## Limits of this evidence

- The fake model measures the app's own overhead, limits and failure handling. It does not measure the
  real model's speed, rate limits or answer quality. No real-model load test has been run (cost).
- One local machine, one process, SQLite. No hosted run yet: that comes with Nikhil's deployment.
- Retry and fallback rates are 0% here because the scripted model always answers correctly. The real
  rates come from the trace report on real use.
- A classifier call still running when its 10-second wait ends is not recorded, so a very slow call
  can be missing from a trace.
- A step's `attempt` counts finished answer checks plus one, so `finalize` after one passing check
  shows attempt 2.
