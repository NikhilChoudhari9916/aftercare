# Request IDs, step traces and an Ask limit (workflow coordinator)

- **Date:** 2026-12-09
- **Owner:** Tirth (the "Gopal" part of the Assignment 6 work plan: orchestration and reliability)
- **Reviewer:** Vinaya Rekha
- **Status:** design, approved by Tirth for planning; the trace field names still need the team's agreement (see "Agree first")

## Why

Assignment 6 asks each of us for evidence. Tirth's part is the reliability evidence: a working pipeline,
trace examples, a short latency / concurrency / failure report, and a description of how queues, worker
limits and backpressure handle more requests. Rekha builds her metrics view from the same traces, and
Nikhil deploys the app that writes them. Today AfterCare cannot show any of this:

- There is **no request ID**. A question's `QALog` row, its `LLMUsage` rows and the UI call that started it
  cannot be tied together.
- `QALog` keeps **one row per question** with the total time and the gate time only. There is no time per
  step (router, agent, each tool, checks), so a slow or failed step cannot be found.
- Upload, Summary, Schedule, calendar and visit prep keep **no timing at all**.
- **Ask has no limit** on questions running at once. Upload already has one (2 workers, 20 waiting, then
  503 "busy"; ADR-0058).

## What we are building (the "workflow coordinator")

The team chose a coordinator that **records and limits the existing workflows**. It does **not** split a
multi-part question or merge answers (that orchestrator stays future work, ADR-0063), and it changes no
workflow's behaviour except the new Ask limit.

1. **Request ID** on every backend request, sent by the UI and returned to it.
2. **Step traces** stored in two new database tables, with **no patient text**.
3. **A limit on simultaneous Ask questions**, refusing the extra ones at once (backpressure).
4. **Failure and load tests**, a **trace report** command, and a **load-test script** that produce the
   numbers for the handoff report.
5. **Documents**: the agreed trace field list, an ADR, and the handoff report.

### Goals

- Any request can be followed from the UI call through every step by one ID.
- Every step of Ask and upload, and each code-only workflow, records its name, status, time and an error
  category.
- Rekha can compute task success, p50/p95 latency, error / retry / fallback rates and tokens per request
  with plain SQL over the two tables.
- Too many simultaneous questions get a fast, friendly "busy" reply instead of piling up.
- Measured numbers for the report come from runs that cost nothing (the scripted fake model).

### Non-goals

- Splitting or merging questions; turning on the summary/schedule agents by default; any prompt, model,
  validator or safety-gate change.
- New libraries (no OpenTelemetry, no log shipper). Charts and dashboards are Rekha's part.
- Changing the existing deadlines, retries or the upload queue numbers (ADR-0058).
- Deployment settings (Nikhil's part). The design only has to work on a hosted copy too.

### Anti-goals (would make this a failure even if it works)

- Any patient text (question, answer, document words, names, medicine names, error messages) in a trace.
- Tracing that can make a request fail, slow it noticeably, or stop the 911 words.
- A "busy" refusal that hides a possible emergency.
- Trace rows that outlive the patient's data deletion or the 30-day rule.

## Constraints from the project

- CLAUDE.md section 13 / ADR-0031: no patient text in logs; IDs, counts and names only.
- ADR-0062: deleting a patient deletes every row tied to them; `app/jobs/cleanup.py` lists the tables.
- `create_all` does not add columns to an existing table, so **new tables, not new columns** on
  `QALog` or `LLMUsage` (the same reason ADR-0055 gave).
- `ui/` talks to the backend only through `ui/api_client.py` and never imports `app/`.
- Safety-path rule: any error falls back to the safer behaviour. Changing safety behaviour needs the
  team's OK and the `aftercare-safety-review` skill (CLAUDE.md section 14 and 16).
- `scripts/check_eval_baseline.py` fingerprints `app/` and `ui/`. Any change here needs a new
  Assignment 5 baseline revision (today `assignment5-bm25-r19`: copy it to `baseline-v19.json`, write
  r20, as done for earlier revisions) and `docs/assignment5/test-matrix.json` updated to the same
  `baseline_id`.
- Unit tests never call the real model or the internet.

## Approaches considered

| | Where traces go | Trade-off | Chosen? |
|---|---|---|---|
| **A** | Two new tables in the existing SQLite database | Queryable by Rekha with SQL; deleted with the patient by the existing cleanup; kept across restarts wherever Nikhil keeps the database. Two small tables to add. | **Yes** (Tirth, 2026-12-09) |
| B | One JSON line per step in a log file | Least code, but Rekha must parse files, patient deletion does not reach the file, and a hosted server may lose it on restart. | No |
| C | OpenTelemetry (standard tracing library) | Industry standard with good viewers, but a new dependency needing team approval and probably a separate collector service. Too heavy for this project. | No |

The team also chose the **workflow coordinator** over the **question splitter** (CLAUDE.md's
orchestrator), because it is smaller and needs no paid evaluation of the unevaluated summary/schedule
agents.

## Design

### 1. Request ID

- A small middleware in `app/main.py` reads the `X-Request-ID` header. If it is present and matches
  `^[0-9a-f]{32}$` (changed from `^[A-Za-z0-9-]{8,64}$` after the PR 1 review, so the ID cannot carry words) it is used; otherwise a new `uuid4().hex` is made. The ID is put in a
  `contextvars.ContextVar` (`app/tracing.py`) and returned in the response's `X-Request-ID` header.
  Anything that does not match the pattern is ignored, never stored, so the header cannot carry text.
- `ui/api_client.py` makes a new ID for every backend call and sends it. The UI keeps no other state.
- Background work (the upload "extract" job, "enrich and index", aide alert emails) runs in other
  threads, where the context variable is empty. The request ID is passed **explicitly** into the job
  function when it is queued. *(Builder-check call, Claude:)* a job gets **no `RequestTrace` row of its
  own**: its steps are `TraceStep` rows under the request that queued it, named `job:<node>` (for
  example `job:extract`), `job:enrich`, `job:index` and `alert_email`. They are written in one commit
  when the job ends. So `POST /documents` has its own row (`workflow="upload"`) and the extraction steps
  appear under it; "enrich and index" appears under the `PUT /profile` request (`workflow="profile"`).
- *(Builder-check call, Claude:)* if a valid incoming ID already has a `RequestTrace` row (a retry or a
  reused ID), the backend replaces it with a new `uuid4().hex` and returns that one. IDs are never
  merged.

### 2. Tables (`app/models.py`)

**`RequestTrace`**: one row per traced request.

| Field | Meaning |
|---|---|
| `id` | the request ID (primary key) |
| `created_at` | start time (UTC) |
| `workflow` | `ask`, `upload`, `profile`, `summary`, `schedule`, `plan`, `calendar`, `reminder_time`, `visit_prep`, `memory`, `other` |
| `route` | the route **template**, e.g. `/patients/{patient_id}/ask` (never the filled-in path) |
| `method` | `GET`, `POST`, … |
| `patient_id` | when the route names one; null otherwise |
| `user_id` | when signed in; null otherwise |
| `http_status` | the status code returned |
| `outcome` | for Ask, `QALog.outcome` (emergency, answered, redirect, out_of_scope, fallback); otherwise `ok` or `error` |
| `error_category` | see the list below; null when none |
| `total_ms` | wall time of the request |

**`TraceStep`**: one row per step inside a request.

| Field | Meaning |
|---|---|
| `id` | row ID |
| `request_id` | the `RequestTrace.id` (indexed) |
| `patient_id` | copied, so patient deletion can remove steps directly |
| `seq` | 1, 2, 3 … in the order the steps started |
| `step` | a fixed name: a graph node name (`safety_gate`, `router`, `agent`, `tools`, `validators`, `retry`, `fallback`, `finalize`, `ingest`, `extract`, `check_quotes`, `normalize`, …), `tool:<tool name>` for each tool call, `model:<purpose>` for each model call, or the workflow name for a code-only workflow |
| `status` | `ok`, `fallback`, `retry`, `error`, `skipped` |
| `error_category` | see below; null when none |
| `attempt` | 1, or 2 for the retried answer / re-extraction |
| `ms` | how long the step took |
| `input_tokens`, `output_tokens` | for `model:` steps only |

**Error categories** (fixed list, no free text): `timeout` (a single call ran out of time),
`deadline` (the question's 40-second deadline had passed), `model_error`, `tool_error`,
`validation_failed`, `busy`, `access_denied` (401/403), `not_found` (404), `bad_input` (4xx other than
these), `internal_error`. Exception messages are never stored, only mapped to a category, because a
message can echo patient text (`_where()` in `question_graph.py` already follows this rule).

Not traced: `/health` and static UI files.

### 3. Recording (`app/tracing.py`)

- `trace_step(step)` is a context manager that measures time and catches the category of an exception
  before re-raising it. Steps are **buffered in memory for the request** and written in **one commit at
  the end** through a separate database session on the same engine (as `UsageRecorder` does), so a
  rollback in the route cannot drop them and tracing adds one small write per request.
- **Tracing never breaks a request:** any error while recording or writing is caught, logged as its type
  only, and the request continues as if tracing were off.
- **Graph nodes:** both graphs wrap each node when it is added
  (`graph.add_node(name, traced(name, node))`), so every node in the Ask and upload graphs is a step
  without editing the nodes. The status comes from what the node returned (for example `fallback` when
  it set `outcome="fallback"`, `retry` for the retry node).
- **Tools:** the `tools` node records one `tool:<name>` step per tool call.
- **Model calls:** a thin wrapper next to `MeteredLLM` records one `model:<purpose>` step per call, with
  tokens, and `timeout` / `deadline` / `model_error` when it fails. `LLMUsage` is unchanged.
  *(Builder-check call, Claude:)* the wrapper is **handed the request's step buffer directly** when the
  route builds it (the way `UsageRecorder` is handed `patient_id`), not through the context variable.
  The safety classifier runs its three calls in its own thread pool, where the context variable is
  empty; handing the buffer over means those calls are traced too and **nothing in `app/safety/`
  changes**. The buffer is thread-safe (a lock around appends).
- **Code-only workflows** (Summary, Schedule, plan, calendar, visit prep, memory, reminder-time) get one
  step each, recorded around the route body.

### 4. Ask limit (backpressure)

- New setting `max_concurrent_questions`, default **8**, in `app/config.py`. A process-wide
  `threading.BoundedSemaphore`, taken with a non-blocking acquire.
- **Order inside the Ask route:** the keyword emergency rules run **first**, exactly as today, so a
  keyword emergency always gets the fixed 911 words, even when Ask is full. Then the existing profile and
  question checks. Only after that is the limit checked, before any model call.
- **A busy reply is treated as Tier 2** (decided by Tirth, 2026-12-09). The model safety classifier has
  not run, and CLAUDE.md section 5 says a question the classifier did not check counts as "needs the care
  team soon". So the reply **leads with the care team line** from the confirmed profile
  (`care_team_lead()` in `app/qa/care_lead.py`, the same line every Tier 2 code reply uses), then the fixed
  words: *"AfterCare is answering many questions right now. Please try again in a minute. If this could
  be an emergency, call 911."* The classifier is **not** run for a refused question, so a busy reply makes
  no model call. HTTP 503, recorded as `error_category="busy"`; the UI shows the text as it shows any
  other Ask error. This is a safety-related reply: it needs the team's OK and the `aftercare-safety-review`
  skill before it is merged, so the limit is its own PR.
- The slot is released in a `finally`, so an error or timeout never leaks a slot.
- Why 8: the backend runs sync routes in a thread pool of about 40; each question can take up to 40
  seconds and makes several model calls. 8 keeps room for the other pages and stays inside a small API
  rate limit. The load test will check this number, and it is a setting, so Nikhil can change it.
- Upload keeps its existing bounded queue (2 workers, 20 waiting). Nothing else gets a new limit.

### 5. Privacy and retention

- No text fields at all: every field is an ID, a fixed name, a number, a time or a category.
- `RequestTrace` and `TraceStep` are added to the patient-deletion list in `app/jobs/cleanup.py`
  (ADR-0062), so deleting a patient deletes their traces.
- Rows with no patient (sign-in, invites) are deleted by the cleanup run after `trace_retention_days`
  (default **30**, matching the patient window).
- Traces are never sent to the model or shown to patients or aides.

### 6. Tests (pytest, fake model only)

- Request ID: generated when missing, kept when valid, replaced when invalid, returned in the header,
  carried into the upload job's steps.
- Steps: an Ask question with the scripted fake model produces gate → router → agent → tool → validators
  → finalize steps in order with one request ID; a validator failure produces `retry` then a second
  `attempt`; a second failure produces `fallback`.
- Failures: model timeout, deadline passed, model error, tool error, and a tracing write that fails
  (the request still answers). Each gets the right category.
- Privacy: after a question with known synthetic words, no trace row contains any of them.
- Limit: with the limit at 1 and a blocked first question, a second question gets 503 `busy` whose text
  starts with the care team line and ends with the 911 sentence, and makes no model call; a keyword
  emergency still gets the 911 words while the limit is full; the slot comes back after an error.
- Deletion: deleting a patient removes their trace rows; old patient-less rows are removed by cleanup.
- Access: traces are never returned by any patient or aide endpoint.
- Existing tests stay green; the Assignment 5 baseline is bumped.

### 7. Report and load test

- `python -m app.trace_report` (like `app.usage_report`): per workflow and step, count, p50 / p95 / max
  ms, error rate by category, fallback and retry rates, and tokens per Ask request. Read-only.
- *(Builder-check call, Claude:)* today `scripts/demo_backend.py` fakes only the upload model; every Ask
  question there has no model and ends in the Tier 2 fallback. So the demo backend also gets a
  **thread-safe scripted Ask model** (in `tests/demo_llm.py`): the classifier says Tier 3, the router
  says MEDICINE, the agent calls one tool and then gives one fixed cited answer about the synthetic
  Patient 1. A setting adds a delay to each fake call. Without this the load numbers would measure only
  the fallback path. It is demo and test code only; the real backend is unchanged.
- `scripts/load_test.py`: runs against a backend started with `scripts/demo_backend.py` (the scripted
  fake model, no key and no cost), sends N simultaneous questions at a few levels (for example 1, 4, 8,
  16), and prints p50 / p95, throughput and how many got 503 `busy`. The fake model's delay is a setting
  so slow model calls can be simulated.
- The handoff report `docs/assignment6/reliability-report.md`: trace examples (synthetic), the measured
  table, failure-test results, and a plain description of queues, worker limits and backpressure (the
  upload queue, the Ask limit, the 40-second deadline, the one validator retry) and what would change
  with more users (more workers, a shared queue, Postgres). Numbers from the fake model are labelled as
  such; they measure the app, not the model service.

### 8. Documents

- `docs/assignment6/trace-fields.md`: the field and category list above, for Rekha and Nikhil to agree.
- ADR-0064 "Request IDs, step traces and an Ask limit", status **Proposed** until the team reviews it;
  CLAUDE.md sections 9 and 11 updated in the same PR.

## Agree first (before building)

The work plan says to agree trace fields and metric names together. Tirth shares
`docs/assignment6/trace-fields.md` with Rekha and Nikhil. Building can start on the parts that do not
depend on names (request ID, the limit, the tests), but the table fields are frozen only after they agree.

## Decided by Tirth

- Workflow coordinator, not the question splitter.
- Traces in the database (approach A).
- A busy Ask reply leads with the care team line (Tier 2), with no classifier call.

## Calls Claude made after the builder check (check these)

- Background jobs file their steps under the request that queued them; no row of their own.
- A reused incoming request ID is replaced with a new one.
- The model-call recorder is handed the step buffer directly, so `app/safety/` is untouched.
- The demo backend gets a thread-safe scripted Ask model so load numbers cover the answered path.

## Left to the builder

- Exact module split inside `app/tracing.py` and how the model-call wrapper sits next to `MeteredLLM`.
- How each code-only route is wrapped (dependency, decorator or a `with` block), as long as each gets one
  step and the route code is not otherwise changed.
- The fake model's delay mechanism for the load test.
- PR split (aim under ~400 changed lines each): suggested order is (1) request ID + tables + recording,
  (2) graph and tool/model steps, (3) Ask limit, (4) report, load test and handoff report.
