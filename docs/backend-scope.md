# Backend scope: what is done, what is missing, in what order, and what needs a decision

Refreshed 2026-12-01 against `main` at commit `b405288` (PR #59). The first version was written
2026-11-29 against `9663c4b`. It is a plan, not a code review: it compares what the project documents
say the backend should do (`CLAUDE.md` sections 9, 11 and 12, the ADRs, `docs/roadmap.md`) with what
the code does today. Every "built" below was checked in the code; anything that could not be checked is
marked **unverified**.

Two pieces of backend work that an earlier version of this note listed as "in progress" are now in
`main`: **aide invite hardening** (PR #58) and **patient data deletion with the 30-day expiry**
(PR #59, ADR-0062). The **"Delete my data" screen** (a "My data" page in the owner's navigation) is
**built and awaiting review and merge**; it is not in `main` (checked: `ui/pages/` has no such page).

**How to read the sizes.** *Small* is one pull request. *Medium* is two or three. *Large* is more.
They are guesses to compare items, not dates.

## 1. The short version

The product's core path is built and works end to end: sign-in, upload, extraction, confirmation,
summary, schedule, calendar, a safety gate and cited Ask. Since the first version of this note, four
whole groups moved from "missing" to "built": usage accounting and deadlines (group C, first half),
aide access with its hardening (group B), emergency alerts to an aide, and deleting a patient's data
with the 30-day expiry (group A, except encryption). What is **not** built:

| # | Group | State today | Size left | Blocks real patients? |
|---|---|---|---|---|
| A | **Privacy and data lifecycle** | **Built** (ADR-0062): delete on request and the 30-day expiry, but the automatic run is **off by default** and the "Delete my data" screen is awaiting merge. **Open:** the encryption plan | Small to medium | **Yes**, until encryption exists and the run is on |
| B | **Aide access** | **Built** (invites, narrowed role, alerts, People page, hardening of PR #58) | Small | No |
| C | **Cost and abuse controls** (security review F6) | **Half built**: usage accounting, per-question deadline, bounded upload line. **Open, deliberately deferred**: spending cap, per-person request limits, upload quota | Medium | Yes, once the app is shared |
| D | **Long-term memory and logs** | Not started | Large | No |
| E | **The other agents** | Not built; **needs a decision** | Large | No |
| F | **Loose ends** | Open | Small each | No |

**Suggested order from here:** merge the "Delete my data" screen and decide whether the automatic
cleanup runs, then D after the encryption plan, then the limits in C when the app is shared. E waits for a decision. Reasons are in section 4.

## 2. What exists today (checked)

- **Routes:**
  - Sign-in: `GET /auth/login`, `GET /auth/callback`, `POST /auth/dev-login` (development only,
    ADR-0037), `POST /auth/logout`, and `GET /me`. Also `GET /health`.
  - Papers: `POST /documents`, `GET /jobs/{id}`, `GET /patients/{id}/extraction`,
    `PUT /patients/{id}/profile`.
  - Schedule and summary: `GET .../summary`, `GET .../schedule`, `PUT .../plan`,
    `POST .../reminder-time`, `GET .../schedule.ics`.
  - Ask: `POST /patients/{id}/ask`.
  - Aide access (ADR-0060): `POST /patients/{id}/invites`, `GET /patients/{id}/access`,
    `DELETE /patients/{id}/invites/{invite_id}`, `DELETE /patients/{id}/access/{user_id}`,
    `PUT .../access/{user_id}/alerts`, `POST .../access/{user_id}/test-alert`, `GET /invites/pending`
    and `POST /invites/{invite_id}/accept`.
  - Deleting data (ADR-0062): `DELETE /patients/{id}?confirm=true`, owner only.
  - Only `GET /patients/{id}/schedule` (and the person's own pending invitations) is open to an aide;
    everything else uses an owner-only check.
- **Tables:** user, patient, patient access, access event, invite, aide alert setting, alert event,
  session, document, document page, job, profile version, profile item, profile change, possible missed
  line, retrieval state, medicine plan, visit plan, chunk, model usage and QA log (`app/models.py`).
- **Backend pieces:** sign-in and roles, background jobs on a bounded queue, extraction, the safety
  gate, retrieval, the question graph (safety gate, router, one medication agent with three read-only
  tools, validators, the paper-support check and the last gate), summary, schedule, calendar, usage
  recording (`python -m app.usage_report`), the alert emails, and the cleanup that deletes a patient's data
  on request and after 30 days (`python -m app.jobs.cleanup`).
- A patient record is created automatically at a user's first sign-in.

## 3. What is done and what is missing, group by group

### A. Privacy and data lifecycle: built, except encryption

The rules are written (ADR-0031, `CLAUDE.md` sections 13 and 15): "patient data is deleted 30 days
after discharge or on request". They are now in code (PR #59, ADR-0062). Checked in `app/jobs/cleanup.py`,
`app/jobs/cleanup_routes.py`, `app/main.py` and `app/config.py`.

| Item | State |
|---|---|
| **A1. Deleting a patient's data** | **Built.** `delete_patient_data` removes, in one transaction, every row of every table that has a `patient_id` (the list is `PATIENT_TABLES`), then the `Patient` row; after the commit it removes the patient's folder under `storage/` and any short-term conversation held in memory. The sign-in identity (`User`) stays, and the owner gets a fresh blank patient so they can upload again. `DELETE /patients/{id}?confirm=true` is owner only (400 without `confirm=true`, 403 for an aide). A test fails if a new table with a `patient_id` is not covered (`tests/jobs/test_cleanup.py`). If the folder cannot be removed, the rows are already gone and the result says so (`files_removed=false`). |
| **A2. 30-day expiry** | **Built.** `expire_old_patients` deletes a patient only when the discharge date plus `patient_retention_days` (30) is past **and** the newest upload is also older than that. A patient with no discharge date, or with no document, is never expired. It also purges finished aide invitations older than `invite_retention_days` (30), which closes the leftover aide email address. Run it by hand with `python -m app.jobs.cleanup`, or set `CLEANUP_INTERVAL_HOURS` above 0 to run it inside the backend. **The default is 0, so nothing deletes by itself until the owner turns it on.** `Patient.discharge_date` is still never written; the date comes from the newest **confirmed** profile version (`ProfileVersion.discharge_date`, text). |
| **A3. Memory cleared properly** | **Built.** Logout clears a person's conversation memory; revoking an aide clears that aide's conversation about the patient; deleting a patient clears every conversation about that patient (`SessionMemory.forget_patient`). |
| **A4. Encryption** | **Open.** A key plan, written as an ADR first, and approval of a library (roadmap finding 6). Needed before any real memory records exist (group D). |
| **A5. "Delete my data" screen** | **Built, awaiting merge** (a "My data" page in the owner's navigation). Not in `main`. |

Limits the ADR-0062 review left for the owner (they are not bugs, and they are not fixed):

- The automatic cleanup run is off by default. Whether turning it on is part of the demo setup is open.
- Alert files written to `outbox/` (when no mail server is set) hold an aide's email address, sit outside
  `storage/` and are not deleted.
- A sweep of orphan folders in `storage/` was **deliberately not built**: run against the wrong database
  it would delete everyone's papers.
- A question or upload that is running at the moment a patient is deleted can still write a usage or log
  row or a file afterwards, and nothing sweeps it (ADR-0062, "Known limits").
- `LLMUsage` and `QALog` rows are deleted with the patient, not anonymised, so spending reports lose that
  patient's history. Whether to keep them with the IDs removed is the owner's call.
- A patient with no discharge date is kept indefinitely; an upload-date fallback has not been asked for.

### B. Aide access (ADR-0032, ADR-0060): built

Built and in `main` (PRs #53 to #55, hardened in #58):

- **Invites:** the owner invites an email, lists who has access, cancels an invitation and removes an
  aide. An invitation lasts `invite_days` (7) and a patient may have at most `max_aides_per_patient` (5)
  aides plus open invitations; a patient may also have at most `max_open_invites_per_patient` (10) invitations open and `max_invites_per_day` (20) created in any 24 hours, and over either limit the request is refused with a 429 (PR #58). The person invited sees it after signing in with the same verified email
  and accepts it. Two accepts at the same moment can no longer both succeed: one wins and the other gets a 409. The app does not email the invitation (the patient tells the aide).
- **The aide's role is narrow** (the owner's decision, 2026-11-30): the aide sees the **schedule** and
  receives the emergency alerts the patient chooses to share, nothing else. Summary, Recommendations,
  the calendar file and Ask are the patient's own.
- **Emergency alerts:** off until the patient turns them on for a named aide; Tier 1 by default, Tier 2
  optional; sent only after the patient has their own reply; the email holds no health details; at most
  one alert per aide in 30 minutes; a failed classifier never sends one. Sent by SMTP when `SMTP_*` is
  set in `.env`, otherwise written to the `outbox/` folder. The owner can send a test email.
- **Audit:** invite, accept, cancel, revoke and alert changes are recorded as access events (IDs only).
- **The People page** (`/access`) and the aide's view of the schedule are in the UI.

Still open:

- The hardening limits recorded in the ADR-0060 review are closed: the double-accept error (now a 409), the missing
  limit on how fast invites can be made (now per-patient limits), and the aide's email staying in the `Invite`
  table (finished invitations are purged by the cleanup run, which is off by default, see A2).
- **A decision:** which email provider sends the alerts beyond a demo (ADR-0060 says a free Gmail
  account with an app password is for the demo only).
- Run the `security-reviewer` skill on the finished access code (it has not been recorded as run on the
  new routes: **unverified**).

### C. Cost and abuse controls (security review F6): half built

**Built (PRs #48, #49 and #52):**

- **Usage accounting (ADR-0055).** Every model call that gets an answer is recorded in `LLMUsage`:
  patient, user, purpose, model, token counts, an estimated cost and the call's duration. No text.
  `python -m app.usage_report` prints it. The extraction eval also reports tokens and cost and stops at
  a budget.
- **One deadline for a question's model calls (ADR-0058):** `question_deadline_seconds`, 40 seconds, one
  attempt and no retries inside it. A keyword emergency still gets the fixed 911 words.
- **A limit for the whole drug-label lookup:** `external_total_seconds`, 10 seconds.
- **A bounded upload line:** `job_queue_limit`, 20 waiting behind the two workers. A full line refuses an
  upload with a plain "busy" message before anything is saved.

**Open, and deliberately deferred until the app is shared** (ADR-0055 and ADR-0058 say the numbers are
guesses until there is real use to measure):

- A spending cap, with a plain refusal when it is reached. Nothing is limited yet.
- Per-user and per-patient request limits, a cap on questions at the same time, and an upload quota.
- Rate limits on the sign-in routes, a limit on denied-access events growing the table, and an audit
  event for failed sign-ins (from `docs/roadmap.md`; not re-checked in the code: **unverified**).
- What the question deadline does not cover: retrieval, the database and tools can still run past it
  (ADR-0058).

**A decision** is needed on the limits (numbers) and on what the patient sees when one is hit.

### D. Long-term memory and logs (ADR-0029, ADR-0030): not started

`CLAUDE.md` lists the tables `SymptomLogEntry`, `DoseLogEntry`, `SavedQuestion` and `Preference`, and the
routes `POST symptoms`, `POST doses`, `GET|POST questions`, `GET visit-prep` and `GET|DELETE memory`.
None exists: `app/memory/` holds only the session store (`session.py`), and there are no such tables
or routes. It needs the tables, the routes, read-only tools, a visit-prep view, the lifecycle (delete and
expiry, from A), a two-patient leak test (ADR-0031) and the encryption plan (A4). It is the largest
group. Nothing else depends on it. Note that ADR-0060 took the dose and saved-question records away from
the aide: they are the patient's own.

### E. The other agents (ADR-0025, ADR-0036, ADR-0044): not built, needs a decision

`CLAUDE.md` section 4 describes an orchestrator plus schedule and summary agents. In the code there is a
**router** (Haiku) and **one medication agent** (Sonnet, three read-only tools: `get_confirmed_medicines`,
`search_patient_document`, `read_original_medicine_entries`). A question the router calls a schedule
question gets a fixed pointer to the Schedule page, and an out-of-scope question gets a fixed reply
(`app/agents/question_graph.py`). There is no orchestrator, no schedule agent, no summary agent and no
diet answers beyond what the medication agent finds in the papers. `get_schedule`, `search_fda_label` and
`lookup_rxnorm` are registered tools, but the medication agent is not given them, and the RxNorm tool is
switched off in Ask (the FDA label is read by code for the plain "what is it for?" reply, ADR-0048).

**The blocker described in the first version of this note has changed.** It said ADR-0046 forbids
model-written text. ADR-0059 replaced that rule: model-written answers are released again, behind the
checks. What remains is that the **last gate accepts only verified original paper passages as sources**
(ADR-0059, ADR-0061), so a schedule agent that cites the schedule, or any agent that cites a label or a
glossary, would need that gate changed first. That is a safety-code decision. **Whether to build more
agents at all is still open.**

### F. Loose ends

- **Enrichment and MedlinePlus.** There is no `medlineplus.py`, and nothing in the code creates `LABEL` or
  `TERM` chunks: the upload pipeline stops after the patient confirms and the papers are chunked. The FDA
  label is fetched only when a plain "what is it for?" question needs it (ADR-0048). `CLAUDE.md` section
  2 still lists storing labels and MedlinePlus definitions. ADR-0045 and ADR-0046 say outside sources are
  not evidence. **Decision:** drop the stored-label and MedlinePlus plan from the documents.
- **Security review items** (`docs/assignment/security-review.md`, last checked against an older commit):
  - F6 is the group C work above.
  - F9 on revoke is closed (see A3); on patient delete it waits for A1.
  - F5 (follow-up buttons skip the validators): the code now keeps only follow-ups that are in a fixed
    list (`SAFE_FOLLOWUPS`), and the model's own suggestions are not shown (ADR-0059). The review still
    says "open": it needs a re-audit (**unverified**).
  - F10 (the rewritten question): the router no longer uses a model-written rewrite; code resolves "it"
    to the named medicine. The review says "partly fixed": re-audit needed (**unverified**).
- **A PDF saved with Windows "Print to PDF"** is rejected with the message "scan or photo". One line of
  wording could mention "Print to PDF" (checked: `app/ingestion/pdf_reader.py` still says only "looks
  like a scan or photo").
- **A read-aloud button** is in the MVP list in `CLAUDE.md` section 2. No code for it exists in `ui/`.
- **Prompt v12** is drafted and not adopted; **the live evaluation of model-written answers has not been
  run in full** (see the handoff note). That is evaluation work, not backend work.
- **A held-out retrieval set (R1)** is still listed as open in `docs/handoff.md`.
- **Later, in the hosting phase (ADR-0020):** S3 storage, Postgres and rate limits on sign-in.
  `CLAUDE.md` section 19 says to create no cloud resources before then.

## 4. Suggested order, and why

1. **A. Finish the lifecycle.** The deletion and expiry code is in `main`. Left: merge the "Delete my
   data" screen, decide whether the automatic cleanup run is on, and the encryption plan (A4).
2. **The security review of the access and deletion code** (not recorded as run: **unverified**).
3. **A4, then D. Long-term memory and logs.** The encryption plan first (an ADR), then the records.
4. **C, the limits.** When the app is going to be shared. Use the numbers `app.usage_report` shows by
   then: that is why accounting came first.
5. **E. Other agents** only after the decision above.
6. **F** items are picked up as they come; the document fixes were this refresh.

## 5. Decisions needed from the team

1. **E:** build more agents (and let the last gate accept more than paper passages), or keep the router
   plus one agent?
2. **A2:** turn on the automatic cleanup run (`CLEANUP_INTERVAL_HOURS`) for the demo? Add an upload-date
   fallback for patients with no discharge date? Keep usage and log rows with the IDs removed? Can the
   patient opt to keep their data?
3. **C:** the limits (requests per user, uploads, spending cap) and what the patient sees when one is hit.
4. **A4:** which encryption approach and library, written as an ADR first.
5. **F:** drop the MedlinePlus and stored-label enrichment from scope?
6. **B:** which email service sends alerts beyond a demo.
7. **Reviews:** teammate review of ADR-0049 to ADR-0062 (see `docs/handoff.md`).

## 6. What this document does not cover

Screens, the evaluation of prompts and models, deployment and hosting, and a re-run of the live Tier 1
safety eval. Nothing here changes any behavior.
