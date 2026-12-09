# Request IDs, Step Traces and an Ask Limit — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tag every backend request with an ID, record each workflow step (name, status, time, error category, tokens; never patient text) in two new tables, cap simultaneous Ask questions, and produce the trace report and load-test numbers for the Assignment 6 handoff.

**Architecture:** A request-ID middleware puts a per-request `TraceBuffer` in a context variable; graph nodes, tool calls, model calls and code-only routes append `StepRecord`s to it; the middleware writes `RequestTrace` + `TraceStep` rows in one commit at the end. Background jobs receive the buffer explicitly and flush their own steps. A process-wide semaphore limits Ask.

**Tech Stack:** Python 3.12, FastAPI/Starlette middleware, SQLModel/SQLite, LangGraph, pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-09-request-traces-design.md`

## Global Constraints

- No patient text in any trace field: only IDs, fixed names, numbers, times and categories. Exception messages are never stored, only mapped to a category.
- New tables only; no new columns on existing tables (`create_all` cannot add them).
- Tracing never fails or noticeably slows a request: every recording/writing error is caught and logged as its type only.
- `app/safety/`, `app/qa/validators.py`, prompts, model IDs, deadlines, retries and the upload queue numbers are unchanged.
- Error categories, exactly: `timeout`, `deadline`, `model_error`, `tool_error`, `validation_failed`, `busy`, `access_denied`, `not_found`, `bad_input`, `internal_error`.
- Step statuses, exactly: `ok`, `fallback`, `retry`, `error`, `skipped`.
- Request ID pattern: `^[0-9a-f]{32}$` (narrowed after the PR 1 review); a trace's patient ID is set only by a passed access check; otherwise a new `uuid4().hex`. A valid ID that already has a `RequestTrace` row is also replaced.
- `ui/` changes only `ui/api_client.py` and never imports `app/`.
- Settings (in `app/config.py`): `max_concurrent_questions: int = Field(default=8, ge=1)`, `trace_retention_days: int = Field(default=30, ge=1)`, `tracing_enabled: bool = True`.
- Busy reply text after the care-team line, exactly: `AfterCare is answering many questions right now. Please try again in a minute. If this could be an emergency, call 911.`
- Every PR that touches `app/` or `ui/` ends with an Assignment 5 baseline bump: copy `docs/assignment5/baseline.json` to `baseline-v<N>.json` (N = current revision number, today 19), regenerate the fingerprint as the earlier revisions did (`scripts/check_eval_baseline.py`), set `baseline_id` to `assignment5-bm25-r<N+1>` in `baseline.json` and `docs/assignment5/test-matrix.json`, and note the change in `change_note`. `pytest tests/test_eval_baseline.py tests/test_eval_matrix.py` must pass.
- Commits: Conventional Commits ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Stop before pushing; Tirth reviews.
- Four PRs, each under ~400 changed lines where possible: **PR1** Tasks 1–3, **PR2** Tasks 4–6, **PR3** Task 7 (safety; merged only after the team's OK), **PR4** Tasks 8–10.

## Review Focus

1. **A step that raises inside a graph node** (e.g. a tool that throws): the question must still end in the existing safe fallback, and the trace must show that step as `error` with a category — test in Task 4.
2. **The classifier's three calls on its own threads**: they must appear as three `model:safety_classifier` steps under the same request — test in Task 5.
3. **Two simultaneous requests**: their steps must never mix (each buffer is per request) — test in Task 2.
4. **The database write for traces failing** (locked SQLite, missing table): the request still returns its normal answer — test in Task 2.
5. **Busy while a keyword emergency arrives**: the 911 words still come back, with no 503 — test in Task 7.

---

## File Structure

| File | Responsibility |
|---|---|
| `app/tracing.py` (create) | Categories, statuses, `StepRecord`, `TraceBuffer`, the context variable, `trace_step()`, `traced_node()`, `error_category()`, `flush()`, workflow names by route |
| `app/trace_middleware.py` (create) | Request-ID middleware: read/make the ID, set the buffer, write the trace after the response |
| `app/models.py` (modify) | `RequestTrace`, `TraceStep` tables |
| `app/config.py` (modify) | three settings above |
| `app/main.py` (modify) | add the middleware; `app.state.trace_engine` |
| `app/tracing_llm.py` (create) | `TracingLLM` wrapper for `model:<purpose>` steps |
| `app/usage.py`, `app/deadline.py` (modify) | `MeteredLLM` chains an incoming `on_usage`; `DeadlinePassed(LLMUnavailable)` |
| `app/agents/question_graph.py`, `app/agents/upload_graph.py` (modify) | wrap nodes; `tool:<name>` steps |
| `app/qa/routes.py`, `app/documents/routes.py`, `app/jobs/extraction.py`, `app/qa/factory.py`, alerts call site (modify) | wire `TracingLLM`, hand the buffer to background work |
| `app/summary/routes.py`, `app/memory/routes.py` (modify) | one step per code-only route |
| `app/jobs/cleanup.py` (modify) | delete traces with the patient; purge old patient-less rows |
| `app/qa/ask_limit.py` (create) | the Ask semaphore and the busy reply |
| `app/trace_report.py` (create) | `python -m app.trace_report` |
| `tests/demo_llm.py`, `scripts/demo_backend.py` (modify) | thread-safe scripted Ask model with a delay |
| `scripts/load_test.py` (create) | simultaneous-question load test |
| `ui/api_client.py` (modify) | send `X-Request-ID` |
| `docs/assignment6/trace-fields.md`, `docs/assignment6/reliability-report.md`, `docs/decisions/0064-request-ids-step-traces-and-an-ask-limit.md`, `docs/decisions/README.md`, `CLAUDE.md` (create/modify) | documents |
| `tests/test_tracing.py`, `tests/test_trace_middleware.py`, `tests/test_tracing_llm.py`, `tests/agents/test_graph_traces.py`, `tests/qa/test_ask_traces.py`, `tests/qa/test_ask_limit.py`, `tests/summary/test_route_traces.py`, `tests/jobs/test_cleanup_traces.py`, `tests/test_trace_report.py`, `tests/test_demo_ask_llm.py`, `tests/ui/test_api_client.py` (create/modify) | tests |

---

## PR1 — request ID, tables, recording

### Task 1: Tracing core and tables

**Files:**
- Create: `app/tracing.py`
- Modify: `app/models.py` (after `QALog`), `app/config.py`
- Test: `tests/test_tracing.py`

**Interfaces:**
- Produces:
  - `ErrorCategory = Literal["timeout","deadline","model_error","tool_error","validation_failed","busy","access_denied","not_found","bad_input","internal_error"]`
  - `StepStatus = Literal["ok","fallback","retry","error","skipped"]`
  - `@dataclass class StepRecord: step: str; status: StepStatus; ms: int; error_category: ErrorCategory | None = None; attempt: int = 1; input_tokens: int | None = None; output_tokens: int | None = None`
  - `class TraceBuffer` (thread-safe via a `threading.Lock`): `__init__(self, request_id: str)`, attributes `request_id`, `patient_id: str | None`, `user_id: str | None`, `workflow: str`, `outcome: str | None`, `error_category: ErrorCategory | None`; methods `add(self, record: StepRecord) -> None` (assigns `seq` in append order), `steps(self) -> list[tuple[int, StepRecord]]`, `take_steps(self) -> list[tuple[int, StepRecord]]` (returns and clears, for job flushes; seq keeps counting).
  - `current_trace: ContextVar[TraceBuffer | None]` (default `None`); `def get_trace() -> TraceBuffer | None`
  - `@contextmanager def trace_step(step: str, *, buffer: TraceBuffer | None = None, attempt: int = 1) -> Iterator[StepRecord]` — uses `buffer` or `get_trace()`; does nothing when both are `None`; times the block; on exception records `status="error"` with `error_category(exc)` and re-raises; the yielded record's `status` may be set by the caller (e.g. `"fallback"`).
  - `def error_category(error: BaseException) -> ErrorCategory` — `DeadlinePassed`→`deadline`; `LLMUnavailable` whose `str()` starts with `APITimeoutError`, or `TimeoutError`→`timeout`; other `LLMError`→`model_error`; anything else→`internal_error`. (`DeadlinePassed` is created in Task 5; until then import-guard is not needed — Task 1 test covers only the other branches, Task 5 adds the deadline case.)
  - `def flush(engine: Engine, buffer: TraceBuffer, *, http_status: int | None, total_ms: int | None, write_request: bool) -> None` — one session, one commit; writes `RequestTrace` only when `write_request` is true, and `TraceStep` rows from `take_steps()`; any exception is caught and logged as `type(error).__name__` only; respects `get_settings().tracing_enabled`.
  - Tables `RequestTrace` and `TraceStep` with exactly the fields in the spec §2 (`TraceStep.id` via `new_id`, `request_id` and `patient_id` indexed, `created_at` on both via `utc_now`).

- [ ] **Step 1: Write failing tests** in `tests/test_tracing.py`:
  - `test_trace_step_records_name_status_and_time` — with a buffer set via `current_trace.set(...)`, a `with trace_step("router")` block yields one record `step=="router"`, `status=="ok"`, `ms >= 0`, seq 1.
  - `test_trace_step_records_error_category_and_reraises` — raising `LLMUnavailable("APITimeoutError")` inside the block re-raises and records `status=="error"`, `error_category=="timeout"`; `LLMError("request rejected (400)")` → `model_error`; `ValueError` → `internal_error`.
  - `test_trace_step_without_a_buffer_does_nothing` — no context buffer, no error, nothing recorded.
  - `test_buffer_is_safe_across_threads` — 8 threads × 50 `add()`s → 400 records with seq 1..400, no duplicates.
  - `test_flush_writes_request_and_steps_in_one_commit` — using the `engine` fixture, after `flush(..., write_request=True)` there is one `RequestTrace` with the buffer's ID and its steps with matching `request_id`/`patient_id`.
  - `test_flush_swallows_a_database_error` — flushing to an engine whose tables were not created logs and returns `None` (no exception).
  - `test_no_text_columns` — every column of both tables is in the spec's field list (assert the exact set of column names), so a free-text column cannot be added unnoticed.
- [ ] **Step 2: Run** `pytest tests/test_tracing.py -v` — expected: FAIL (module missing).
- [ ] **Step 3: Implement** `app/tracing.py`, the two tables in `app/models.py` (docstrings citing ADR-0064 and "no patient text"), and the three settings in `app/config.py`.
- [ ] **Step 4: Run** `pytest tests/test_tracing.py -v` — expected: PASS.
- [ ] **Step 5: Commit** `feat(tracing): add trace tables and step recording`.

### Task 2: Request-ID middleware and workflow names

**Files:**
- Create: `app/trace_middleware.py`
- Modify: `app/tracing.py` (add `WORKFLOW_BY_ROUTE` and `workflow_for(route: str) -> str`), `app/main.py`, `tests/conftest.py` (`make_app` sets `app.state.trace_engine = engine`)
- Test: `tests/test_trace_middleware.py`

**Interfaces:**
- Consumes: Task 1 (`TraceBuffer`, `current_trace`, `flush`).
- Produces:
  - `REQUEST_ID_HEADER = "X-Request-ID"`; `def valid_request_id(value: str | None) -> bool`.
  - `class TraceMiddleware` (pure ASGI or `BaseHTTPMiddleware`): skips `/health`; creates the buffer; sets `current_trace`; after the response sets `http_status`, `total_ms`, `route` (the matched route template from `scope["route"].path`, or `"unmatched"`), `patient_id` from path params when not already set, `user_id` if a handler set it, `workflow = workflow_for(route)`, and an `error_category` from the status when none was set (401/403→`access_denied`, 404→`not_found`, 503 with no category→`internal_error`, other 4xx→`bad_input`, 5xx→`internal_error`); writes via `flush(app.state.trace_engine, ..., write_request=True)` off the event loop (`run_in_threadpool`); returns `X-Request-ID` on the response.
  - `WORKFLOW_BY_ROUTE` maps route templates to the spec's names: `/patients/{patient_id}/ask`→`ask`, `/documents`→`upload`, `/patients/{patient_id}/profile`→`profile`, `/patients/{patient_id}/summary`→`summary`, `/patients/{patient_id}/schedule`→`schedule`, `/patients/{patient_id}/plan`→`plan`, `/patients/{patient_id}/schedule.ics`→`calendar`, `/patients/{patient_id}/reminder-time`→`reminder_time`, `/patients/{patient_id}/visit-prep`→`visit_prep`, every `/patients/{patient_id}/memory…`, `/symptoms`, `/doses`, `/questions` route→`memory`; anything else→`other`.
  - Route handlers set `buffer.user_id` and `buffer.patient_id` themselves where needed (Ask: in Task 5; upload: `patient_id` comes from the form, set in Task 5).
- [ ] **Step 1: Write failing tests** in `tests/test_trace_middleware.py` (use the `client` fixture and a signed-in patient fixture already used by `tests/summary/`):
  - `test_a_request_gets_a_new_id_when_none_is_sent` — response header matches `^[0-9a-f]{32}$`; one `RequestTrace` row with that ID, `workflow=="summary"`, `route=="/patients/{patient_id}/summary"`, `http_status==200`.
  - `test_a_valid_incoming_id_is_kept` — sending `X-Request-ID: test-req-0001` returns and stores that ID.
  - `test_an_invalid_incoming_id_is_replaced` — `"bad id with spaces"` and a 65-character ID are replaced; the bad value appears in no row.
  - `test_a_reused_id_gets_a_new_one` — sending the same valid ID twice gives two different stored IDs.
  - `test_health_is_not_traced` — `/health` creates no row.
  - `test_status_codes_map_to_categories` — an aide calling `/patients/{id}/summary` → 403 → `access_denied`; an unknown patient → 404 → `not_found`.
  - `test_simultaneous_requests_do_not_mix_steps` — two threads each call a tiny test-only route added to the app in the test that records one step named after its thread; each `RequestTrace` has exactly its own one step.
  - `test_a_failed_trace_write_does_not_fail_the_request` — with `app.state.trace_engine` pointing at an engine with no tables, the summary request still returns 200.
- [ ] **Step 2: Run** `pytest tests/test_trace_middleware.py -v` — expected: FAIL.
- [ ] **Step 3: Implement** the middleware; in `create_app()` add it (outermost, after `SessionMiddleware` is added so it wraps it) and set `app.state.trace_engine = get_engine()`; update `make_app` in `tests/conftest.py`.
- [ ] **Step 4: Run** `pytest tests/test_trace_middleware.py -v` then `pytest -q` — expected: PASS, full suite green.
- [ ] **Step 5: Commit** `feat(tracing): add request IDs and per-request traces`.

### Task 3: UI sends the request ID; PR1 docs and baseline

**Files:**
- Modify: `ui/api_client.py` (`_send`, `google_available`, `me`), `tests/ui/test_api_client.py`
- Create: `docs/assignment6/trace-fields.md`, `docs/decisions/0064-request-ids-step-traces-and-an-ask-limit.md`
- Modify: `docs/decisions/README.md`, `CLAUDE.md` (section 9 tables list; section 11 note that every response carries `X-Request-ID`), Assignment 5 baseline files

**Interfaces:**
- Produces: every backend call from the UI carries `X-Request-ID: <uuid4().hex>` (new per call).

- [ ] **Step 1: Write failing test** `test_every_backend_call_sends_a_fresh_request_id` in `tests/ui/test_api_client.py`: with an `httpx.MockTransport` capturing requests, two calls send two different headers matching `^[0-9a-f]{32}$`.
- [ ] **Step 2: Run** `pytest tests/ui/test_api_client.py -v` — expected: FAIL.
- [ ] **Step 3: Implement** the header in the three call sites.
- [ ] **Step 4: Run** `pytest tests/ui -q` — expected: PASS.
- [ ] **Step 5: Write docs.** `trace-fields.md`: both tables' fields, categories, statuses, step names, workflow names, privacy and retention, and a line "Agreed by: Tirth, Rekha, Nikhil (date)" left blank for the team. ADR-0064, status **Proposed**, covering: request ID, the two tables, no text, deletion/retention, and the Ask limit with the care-team-led busy reply (decided by Tirth 2026-12-09, needs team OK). Add it to the ADR index.
- [ ] **Step 6: Baseline bump** (Global Constraints), then `pytest -q && ruff check . && ruff format --check .` — expected: all pass.
- [ ] **Step 7: Commit** `feat(ui): send a request ID with every backend call` and `docs: trace fields and ADR-0064`.

---

## PR2 — steps inside the workflows

### Task 4: Graph nodes and tool calls

**Files:**
- Modify: `app/tracing.py` (add `traced_node`), `app/agents/question_graph.py` (node registration loop ~line 827 and `tools` node ~line 619), `app/agents/upload_graph.py` (lines 116–119)
- Test: `tests/agents/test_graph_traces.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `def traced_node(name: str, node: Callable[[S], dict], *, prefix: str = "", buffer: TraceBuffer | None = None) -> Callable[[S], dict]` — runs the node inside `trace_step(prefix + name, buffer=buffer)`; sets status from the returned update: `"fallback"` if `update.get("outcome") == "fallback"` or `name == "fallback"`; `"retry"` if `name == "retry"`; attempt = `update.get("attempts")` or the state's `attempts` when present, else 1.
  - `build_question_graph` registers `traced_node(name, node)`; `build_upload_graph(llm, settings, trace: TraceBuffer | None = None)` registers `traced_node(name, node, prefix="job:", buffer=trace)` and `iter_upload(..., trace=None)` passes it through.
  - In `tools`, each `run_tool(...)` call is inside `trace_step(f"tool:{call.name}")`; a result with `ok` false sets that record's `status="error"`, `error_category="tool_error"`. The `stop: tool_limit` return records a `tool_limit` step with `status="fallback"`.
  - The `validators` node sets its record's `error_category="validation_failed"` when checks failed (status stays `ok`; the next node shows `retry` or `fallback`).
- [ ] **Step 1: Write failing tests** in `tests/agents/test_graph_traces.py`, driving `run_question` with the existing `FakeLLM` scripts from `tests/qa/test_ask_api.py` (`script_question`, `cited_answer`) under a buffer set in the context:
  - `test_an_answered_question_records_each_node_in_order` — step names in order start `safety_gate`, `load_context`, `router`, `agent`, `tool:search_patient_document`, `tools`, `agent`, `validators`, `finalize`; all `ok`.
  - `test_a_failed_check_records_retry_then_a_second_attempt` — script a first answer the validators reject and a good second: steps include `retry` (status `retry`) and a second `agent` with `attempt == 2`.
  - `test_two_failed_checks_record_fallback` — the last step is `fallback` with status `fallback`.
  - `test_a_tool_that_raises_still_ends_in_the_safe_fallback` (Review Focus 1) — monkeypatch `run_tool` to raise `RuntimeError`; the question's outcome is `fallback`; a `tool:` step has `status=="error"`, `error_category=="internal_error"`.
  - `test_the_upload_graph_records_job_steps` — `iter_upload(..., trace=buffer)` with the fake extraction records `job:ingest`, `job:extract`, `job:check_quotes`, `job:normalize`.
- [ ] **Step 2: Run** `pytest tests/agents/test_graph_traces.py -v` — expected: FAIL.
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Run** `pytest tests/agents tests/qa -q` — expected: PASS.
- [ ] **Step 5: Commit** `feat(tracing): record graph nodes and tool calls`.

### Task 5: Model-call steps and background work

**Files:**
- Create: `app/tracing_llm.py`
- Modify: `app/deadline.py` (add `class DeadlinePassed(LLMUnavailable)`, raised by `_remaining()` with the same message), `app/usage.py` (`MeteredLLM.complete/extract` accept `on_usage: OnUsage | None = None` and call both), `app/tracing.py` (`error_category` deadline branch), `app/qa/routes.py` (ask: wrap order and buffer fields; `_alert_aides` gets the buffer), `app/documents/routes.py` (upload: `buffer.patient_id`; pass `trace=get_trace()` into `run_extraction_job`; profile confirm: warm-up gets the buffer), `app/jobs/extraction.py` (`run_extraction_job(..., trace: TraceBuffer | None = None)` passes it to `iter_upload` and flushes with `write_request=False` at the end, including after a crash), `app/qa/factory.py` (`warm_patient_index(..., trace=None)` records `job:index`), the alert sender call (records `alert_email`)
- Test: `tests/test_tracing_llm.py`, `tests/qa/test_ask_traces.py`

**Interfaces:**
- Consumes: Tasks 1, 4.
- Produces:
  - `class TracingLLM(inner: LLM, buffer: TraceBuffer)` with `complete(**kwargs)` and `extract(**kwargs)`: records `model:<purpose>` (purpose via `app.usage.purpose_of`), passes its own `on_usage` to capture tokens into the record, records `error` + `error_category(exc)` and re-raises on failure. It uses the buffer it was handed, never the context variable.
  - Ask wiring: `llm = TracingLLM(DeadlineLLM(MeteredLLM(raw, ...), deadline), buffer)`; the route sets `buffer.user_id = user.id`, `buffer.patient_id = patient_id`, and after `run_question`, `buffer.outcome = result.outcome`. The keyword-emergency path records a `safety_rules` step and `outcome="emergency"`.
  - Upload wiring: `MeteredLLM` is wrapped as `TracingLLM(MeteredLLM(...), buffer)` and handed to the job together with `trace=buffer`.
- [ ] **Step 1: Write failing tests.** `tests/test_tracing_llm.py`:
  - `test_a_model_call_records_purpose_and_tokens` — fake inner returning usage 10/5 → one `model:router` step (schema `Route`) with tokens 10/5.
  - `test_a_passed_deadline_records_deadline` — `TracingLLM(DeadlineLLM(fake, deadline=0))` raises `DeadlinePassed` (still an `LLMUnavailable`) and records `error_category=="deadline"`.
  - `test_a_timeout_records_timeout` — inner raising `LLMUnavailable("APITimeoutError")` → `timeout`.
  - `test_metered_llm_still_records_usage_when_an_on_usage_is_passed` — one `LLMUsage` row and the passed callback called once.

  `tests/qa/test_ask_traces.py` (fixtures from `tests/qa/test_ask_usage.py`):
  - `test_one_question_has_one_request_with_all_its_steps` — one `RequestTrace` with `workflow=="ask"`, `outcome=="answered"`, `user_id` set; its steps include three `model:safety_classifier` (Review Focus 2), one `model:router`, two `model:agent`, all under the same `request_id`.
  - `test_a_keyword_emergency_records_rules_and_no_model_steps`.
  - `test_no_trace_row_contains_the_question_or_answer_words` — after asking "What dose of furosemide is listed?", no string column of any `RequestTrace`/`TraceStep` row contains `furosemide` or `dose` (case-insensitive), and none contains the scripted answer's text.
  - `test_upload_steps_are_filed_under_the_upload_request` — upload with the `InlineJobRunner`; the `POST /documents` request's steps include `job:extract` and `model:upload_extract`.
- [ ] **Step 2: Run** both test files — expected: FAIL.
- [ ] **Step 3: Implement** as in Interfaces. `DeadlinePassed` must keep every existing `except LLMUnavailable` path working unchanged.
- [ ] **Step 4: Run** `pytest -q` — expected: PASS (including `tests/test_deadline.py`, `tests/test_usage.py`, `tests/qa/test_ask_deadline.py`).
- [ ] **Step 5: Commit** `feat(tracing): record model calls and background job steps`.

### Task 6: Code-only workflows, deletion and retention

**Files:**
- Modify: `app/summary/routes.py`, `app/memory/routes.py`, `app/jobs/cleanup.py`
- Test: `tests/summary/test_route_traces.py`, `tests/jobs/test_cleanup_traces.py`

**Interfaces:**
- Consumes: Tasks 1–2.
- Produces:
  - Each of these routes wraps its body in `with trace_step("<workflow>")`: summary, schedule, plan, calendar, reminder_time, visit_prep, and each memory route (`memory`). No other change to the routes.
  - `RequestTrace` and `TraceStep` added to `PATIENT_TABLES` (steps before requests).
  - `expire_old_patients` also deletes `RequestTrace`/`TraceStep` rows with `patient_id IS NULL` older than `trace_retention_days`, and `ExpiryResult` gains `traces_purged: int = 0`, logged by `run_cleanup`.
- [ ] **Step 1: Write failing tests:**
  - `test_each_code_only_page_records_one_step` (parametrised over the seven route kinds): the request has exactly one step named after its workflow, status `ok`.
  - `test_deleting_a_patient_deletes_their_traces` — after `DELETE /patients/{id}?confirm=true`, no trace row has that `patient_id`.
  - `test_old_patientless_traces_are_purged_and_new_ones_kept` — rows dated 31 and 1 days ago; cleanup removes only the old one and reports `traces_purged == 1`.
- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q` — expected: PASS.
- [ ] **Step 5: Baseline bump** (Global Constraints); `ruff check . && ruff format --check .`.
- [ ] **Step 6: Commit** `feat(tracing): trace code-only pages; delete traces with the patient`.

---

## PR3 — the Ask limit (safety change; merge only after the team's OK)

### Task 7: Ask limit with a care-team-led busy reply

**Files:**
- Create: `app/qa/ask_limit.py`
- Modify: `app/qa/routes.py` (inside `ask`, after the question-length check and before `QuestionDeps` is built)
- Test: `tests/qa/test_ask_limit.py`

**Interfaces:**
- Consumes: `care_team_lead(profile)` from `app/qa/care_lead.py`; `get_trace()`.
- Produces:
  - `BUSY_MESSAGE = "AfterCare is answering many questions right now. Please try again in a minute. If this could be an emergency, call 911."`
  - `class AskLimit(max_concurrent: int)` with `try_enter(self) -> bool` (non-blocking) and `leave(self) -> None`; `def get_ask_limit() -> AskLimit` FastAPI dependency returning one process-wide instance built from `max_concurrent_questions` (cached).
  - `def busy_reply(profile: ConfirmedProfile) -> str` → `f"{care_team_lead(profile)}\n\n{BUSY_MESSAGE}"` (use the same separator other Tier 2 code replies use with `care_team_lead`).
  - When full: `HTTPException(503, detail=busy_reply(profile))`, `buffer.error_category = "busy"`, a `ask_limit` step with status `skipped`. The slot is released in `finally` around the rest of the route.
- [ ] **Step 1: Write failing tests** (override `get_ask_limit` with `AskLimit(1)`):
  - `test_a_second_question_while_one_runs_gets_busy` — hold the only slot with `try_enter()`; the question returns 503 whose detail starts with the care-team line and ends with `BUSY_MESSAGE`; the `FakeLLM` received no calls; the `RequestTrace` has `error_category=="busy"`.
  - `test_a_keyword_emergency_still_gets_911_when_full` (Review Focus 5) — slot held; "my chest hurts really badly" → 200 with the fixed 911 text.
  - `test_the_slot_comes_back_after_an_error` — make `run_question` raise; next question gets a slot.
  - `test_the_slot_comes_back_after_an_answer`.
- [ ] **Step 2: Run** `pytest tests/qa/test_ask_limit.py -v` — expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q` — expected: PASS.
- [ ] **Step 5: Run the `aftercare-safety-review` skill** on the diff; record its result in the PR body. Update ADR-0064 and CLAUDE.md section 5 (one line: a busy Ask reply is Tier 2 and leads with the care team line). Baseline bump.
- [ ] **Step 6: Commit** `feat(ask): limit simultaneous questions with a care-team-led busy reply`.

---

## PR4 — measuring and the handoff report

### Task 8: Trace report command

**Files:**
- Create: `app/trace_report.py`
- Test: `tests/test_trace_report.py`

**Interfaces:**
- Produces: `def build_report(db: Session, *, since: datetime | None = None) -> TraceReport` (Pydantic) and `main()` for `python -m app.trace_report [--since-hours N]`. `TraceReport` holds, per workflow: `requests`, `p50_ms`, `p95_ms`, `max_ms`, `errors_by_category: dict[str, int]`, and for `ask`: `outcomes: dict[str, int]`, `retry_rate`, `fallback_rate`, `busy_rate`, `avg_input_tokens`, `avg_output_tokens`; per step: `count`, `p50_ms`, `p95_ms`, `error_rate`. Percentiles use nearest-rank on sorted values. Read-only.
- [ ] **Step 1: Write failing tests:** `test_percentiles_use_nearest_rank` (values 1..100 → p50 50, p95 95); `test_rates_are_per_ask_request` (4 asks: 1 fallback, 1 busy → 0.25 each); `test_an_empty_database_gives_an_empty_report`; `test_the_report_prints_no_ids` (printed text contains no request or patient IDs).
- [ ] **Step 2–4:** run (FAIL), implement, run (PASS).
- [ ] **Step 5: Commit** `feat(tracing): add the trace report command`.

### Task 9: Demo Ask model and load test

**Files:**
- Modify: `tests/demo_llm.py`, `scripts/demo_backend.py`
- Create: `scripts/load_test.py`
- Test: `tests/test_demo_ask_llm.py`

**Interfaces:**
- Produces:
  - `class DemoAskLLM` in `tests/demo_llm.py`, stateless per call (safe across threads), with `delay_s: float`: `complete()` answers by shape — a call without tools (classifier) returns Tier 3; a call with tools returns a `search_patient_document` tool call when the conversation has no tool result yet, otherwise a fixed cited answer about Patient 1's furosemide that passes the validators against `patient1_profile()` (reuse the wording pattern of `cited_answer` in `tests/qa/test_ask_api.py`); `extract()` with schema `Route` returns MEDICINE and with `GroundingVerdict` returns supported. Each call sleeps `delay_s` first.
  - `scripts/demo_backend.py` overrides `get_question_llm` with `DemoAskLLM(delay_s=float(os.environ.get("DEMO_MODEL_DELAY", "0.5")))`.
  - `scripts/load_test.py --base-url http://127.0.0.1:8000 --levels 1,4,8,16 --rounds 3`: signs in with the dev test login, uploads `data/synthetic/patient1_discharge_summary.pdf`, waits for the job, confirms the profile through the API, then for each level sends that many simultaneous Ask requests (threads + `httpx`) for `--rounds` rounds and prints a table: level, sent, 200s, 503 busy, other errors, p50 ms, p95 ms, requests/second. No patient text printed.
- [ ] **Step 1: Write failing tests:** `test_demo_ask_llm_gives_an_answered_question` (with the Ask fixtures, override `get_question_llm` with `DemoAskLLM(delay_s=0)`: outcome `answered`, one tool step); `test_demo_ask_llm_is_safe_across_threads` (8 threads each run a full question; all answered).
- [ ] **Step 2–4:** run (FAIL), implement, run (PASS).
- [ ] **Step 5: Manual check:** `python scripts/demo_backend.py` then `python scripts/load_test.py --levels 1,4 --rounds 1` prints a table with 200s at both levels.
- [ ] **Step 6: Commit** `test(tracing): scripted demo Ask model and a load-test script`.

### Task 10: Measure and write the handoff report

**Files:**
- Create: `docs/assignment6/reliability-report.md`
- Modify: Assignment 5 baseline files

- [ ] **Step 1: Run the load test** at levels 1, 4, 8, 16 with `DEMO_MODEL_DELAY` 0.5 and 2.0 (fake model, no cost), then `python -m app.trace_report` against the demo database (path printed by `demo_backend.py`).
- [ ] **Step 2: Run the failure tests** `pytest tests/test_tracing_llm.py tests/agents/test_graph_traces.py tests/qa/test_ask_traces.py tests/qa/test_ask_limit.py -v` and keep the summary line.
- [ ] **Step 3: Write the report:** purpose; two trace examples copied from the demo database (synthetic, IDs shortened); the measured table labelled "scripted fake model, local machine, <date>"; failure tests and what each proves; queues, worker limits and backpressure in plain words (upload: 2 workers + 20 waiting → 503; Ask: 8 at once → care-team-led 503; 40-second question deadline; one validator retry; extraction retries); what changes with more users (more workers or processes need a shared limit and a shared queue, Postgres instead of SQLite); limits of the evidence (fake model measures the app, not the model service; no hosted run yet — Nikhil's deployment).
- [ ] **Step 4: Baseline bump; `pytest -q && ruff check . && ruff format --check .`** — all pass.
- [ ] **Step 5: Commit** `docs(assignment6): reliability report with traces and load numbers`.
