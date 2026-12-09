# Trace fields: what every request records

**Purpose:** one shared list of names for request traces, so the orchestration work (Tirth), the
deployment (Nikhil) and the metrics view (Rekha) use the same fields. The decision is ADR-0064.

**Agreed by:** Tirth ☐ · Rekha ☐ · Nikhil ☐ (tick and date when agreed; the fields are frozen after that)

## The request ID

- Every backend request except `/health` has one. The web app makes a new one for every backend call
  and sends it as `X-Request-ID`; the backend returns it in the same response header.
- The backend keeps a sent ID only when it is 32 lowercase hex characters (the UI's own format) and
  not used before, so it cannot carry words. Otherwise it makes a new one. Anything else in the header is ignored, never stored.
- Background work (reading the PDF, building the search index, aide alert emails) is filed under the
  request that started it.

## `requesttrace`: one row per request

| Field | Type | Meaning |
|---|---|---|
| `id` | text | the request ID |
| `created_at` | time (UTC) | when the request started |
| `workflow` | name | see "Workflow names" |
| `route` | name | the route template, such as `/patients/{patient_id}/ask`, never the filled-in path |
| `method` | name | `GET`, `POST`, `PUT`, `DELETE` |
| `patient_id` | ID or empty | only when the access check for that patient passed; empty for refused requests |
| `user_id` | ID or empty | when someone is signed in |
| `http_status` | number | the status code returned |
| `outcome` | name | for Ask: `emergency`, `answered`, `redirect`, `out_of_scope`, `fallback`; otherwise `ok` or `error` |
| `error_category` | name or empty | see "Error categories" |
| `total_ms` | number | how long the request took, in milliseconds |

## `tracestep`: one row per step inside a request

| Field | Type | Meaning |
|---|---|---|
| `id` | ID | row ID |
| `request_id` | text | the request it belongs to |
| `patient_id` | ID or empty | copied from the request, so deletion is direct |
| `created_at` | time (UTC) | when the row was written |
| `seq` | number | 1, 2, 3 … in the order the steps started |
| `step` | name | see "Step names" |
| `status` | name | `ok`, `fallback`, `retry`, `error`, `skipped` |
| `error_category` | name or empty | see "Error categories" |
| `attempt` | number | 1, or 2 for a retried answer or re-extraction |
| `ms` | number | how long the step took |
| `input_tokens`, `output_tokens` | number or empty | model-call steps only |

## Workflow names

`ask`, `upload`, `profile` (confirming the papers; the search index is built under it), `summary`,
`schedule`, `plan`, `calendar`, `reminder_time`, `visit_prep`, `memory` (symptom, dose and question
reports), `other` (sign-in, invites, everything else).

## Step names

- Ask graph: `safety_gate`, `load_context`, `router`, `agent`, `tools`, `validators`, `retry`,
  `fallback`, `finalize`, and the fixed-reply nodes (`emergency`, `paper_list`, `label_purpose`,
  `clarify_reference`, `schedule_reply`, `out_of_scope_reply`, `document_changes`, `paper_term`).
- `tool:<tool name>`, such as `tool:search_patient_document`.
- `model:<purpose>`: `model:safety_classifier`, `model:router`, `model:agent`, `model:support_check`,
  `model:upload_extract`, `model:reminder_time`, `model:other`.
- Upload: `job:ingest`, `job:extract`, `job:check_quotes`, `job:normalize`; confirming: `job:index`;
  alerts: `alert_email`.
- Plain-code pages: the workflow name itself (`summary`, `schedule`, …).
- The Ask limit: `ask_limit` (status `skipped` when the question was refused as busy).

## Error categories

| Category | When |
|---|---|
| `timeout` | one model call ran out of time |
| `deadline` | the question's 40-second deadline had already passed, so no call started |
| `model_error` | the model service refused or failed |
| `tool_error` | a tool returned an error |
| `validation_failed` | the answer checks failed (the next step shows `retry` or `fallback`) |
| `busy` | Ask was full and the question was refused |
| `access_denied` | not signed in (401) or the wrong role (403) |
| `not_found` | 404, including a patient the person has no access to |
| `bad_input` | any other 4xx |
| `internal_error` | any other failure |

## Privacy and retention

- **No patient text, ever:** no question, answer, document words, names, medicine names or error
  messages. An error is stored only as its category.
- Deleting a patient deletes their trace rows; the 30-day expiry does too (ADR-0062).
- Rows with no patient (sign-in, invites) are deleted after `TRACE_RETENTION_DAYS` (default 30).
- Traces are never sent to a model and never shown to patients or aides.

## Example metrics (for Rekha to confirm)

- Ask task success = `answered` ÷ all Ask requests; fallback rate = `fallback` ÷ all Ask requests.
- p50 / p95 latency per workflow from `requesttrace.total_ms`; per step from `tracestep.ms`.
- Retry rate = Ask requests with a `retry` step ÷ all Ask requests.
- Busy rate = Ask requests with `error_category = 'busy'` ÷ all Ask requests.
- Tokens per Ask request = sum of `input_tokens` / `output_tokens` over its `model:` steps.
