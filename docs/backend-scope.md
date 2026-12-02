# Backend scope: what is done, what is missing, in what order, and what needs a decision

Refreshed 2026-12-01 against `main` at commit `4c7f142` (PR #56). The first version was written
2026-11-29 against `9663c4b`. It is a plan, not a code review: it compares what the project documents
say the backend should do (`CLAUDE.md` sections 9, 11 and 12, the ADRs, `docs/roadmap.md`) with what
the code does today. Every "built" below was checked in the code; anything that could not be checked is
marked **unverified**.

Two other pieces of backend work are **in progress in other sessions** while this note is written:
patient data deletion with the 30-day expiry, and hardening of the aide invites. They are listed as
"in progress" and are not described here. Look at their branches and ADRs for the design.

**How to read the sizes.** *Small* is one pull request. *Medium* is two or three. *Large* is more.
They are guesses to compare items, not dates.

## 1. The short version

The product's core path is built and works end to end: sign-in, upload, extraction, confirmation,
summary, schedule, calendar, a safety gate and cited Ask. Since the first version of this note, three
whole groups moved from "missing" to "built": usage accounting and deadlines (group C, first half),
aide access (group B) and emergency alerts to an aide. What is **not** built:

| # | Group | State today | Size left | Blocks real patients? |
|---|---|---|---|---|
| A | **Privacy and data lifecycle** | **In progress** (another session): deleting a patient's data and the 30-day expiry. Encryption plan not started | Medium | **Yes** |
| B | **Aide access** | **Built** (invites, narrowed role, alerts, People page). Hardening **in progress** (another session) | Small | No |
| C | **Cost and abuse controls** (security review F6) | **Half built**: usage accounting, per-question deadline, bounded upload line. **Open, deliberately deferred**: spending cap, per-person request limits, upload quota | Medium | Yes, once the app is shared |
| D | **Long-term memory and logs** | Not started | Large | No |
| E | **The other agents** | Not built; **needs a decision** | Large | No |
| F | **Loose ends** | Open | Small each | No |

**Suggested order from here:** finish A (in progress), then D after the encryption plan, then the
limits in C when the app is shared. E waits for a decision. Reasons are in section 4.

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
  - Only `GET /patients/{id}/schedule` (and the person's own pending invitations) is open to an aide;
    everything else uses an owner-only check.
- **Tables:** user, patient, patient access, access event, invite, aide alert setting, alert event,
  session, document, document page, job, profile version, profile item, profile change, possible missed
  line, retrieval state, medicine plan, visit plan, chunk, model usage and QA log (`app/models.py`).
- **Backend pieces:** sign-in and roles, background jobs on a bounded queue, extraction, the safety
  gate, retrieval, the question graph (safety gate, router, one medication agent with three read-only
  tools, validators, the paper-support check and the last gate), summary, schedule, calendar, usage
  recording (`python -m app.usage_report`) and the alert emails.
- A patient record is created automatically at a user's first sign-in.

## 3. What is done and what is missing, group by group

### A. Privacy and data lifecycle: in progress

The rules are written (ADR-0031, `CLAUDE.md` sections 13 and 15): "patient data is deleted 30 days
after discharge or on request". As of `main` at `4c7f142` **none of it is in `main`**: the only
deletion code is `delete_patient_files` in `app/storage.py` (files only, no database rows), and nothing
in `app/` removes expired sessions, invites or jobs. With synthetic data this is harmless; with any real
data it is the first thing that must exist.

| Item | State |
|---|---|
| **A1. Deleting a patient's data** | **In progress** in another session. Not described here. |
| **A2. 30-day expiry** | **In progress** in another session. One fact worth keeping: `Patient.discharge_date` exists but nothing in `app/` writes it; the real date is in `ProfileVersion.discharge_date` as text. Which date counts when there is more than one document is a decision for whoever finishes this. |
| **A3. Memory cleared properly** | Logout clears a person's conversation memory. **Revoking an aide now clears that aide's conversation about the patient too** (`app/auth/invites.py`, `revoke_aide`). Clearing it when a patient is deleted waits for A1. |
| **A4. Encryption** | **Open.** A key plan, written as an ADR first, and approval of a library (roadmap finding 6). Needed before any real memory records exist (group D). |

### B. Aide access (ADR-0032, ADR-0060): built

Built and in `main` (PRs #53 to #55):

- **Invites:** the owner invites an email, lists who has access, cancels an invitation and removes an
  aide. An invitation lasts `invite_days` (7) and a patient may have at most `max_aides_per_patient` (5)
  aides plus open invitations. The person invited sees it after signing in with the same verified email
  and accepts it. The app does not email the invitation (the patient tells the aide).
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

- **Hardening: in progress** in another session. Limits that the ADR-0060 review recorded, which that
  session may already have closed (check its branch): the aide's email stays in the `Invite` table until
  a cleanup job exists; two accepts at the same moment could produce an error; there is no limit on how
  fast invites can be made.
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

1. **A. Deleting data and the 30-day expiry** (in progress). The promise in the project documents is
   untrue until it lands, and it must exist before any real data is used. A cheap test that lists every
   table with a `patient_id` and fails if one is not covered keeps a later table from being forgotten.
2. **B hardening** (in progress), then the security review of the access code.
3. **A4, then D. Long-term memory and logs.** The encryption plan first (an ADR), then the records.
4. **C, the limits.** When the app is going to be shared. Use the numbers `app.usage_report` shows by
   then: that is why accounting came first.
5. **E. Other agents** only after the decision above.
6. **F** items are picked up as they come; the document fixes were this refresh.

## 5. Decisions needed from the team

1. **E:** build more agents (and let the last gate accept more than paper passages), or keep the router
   plus one agent?
2. **A2:** which date starts the 30 days, and can the patient opt to keep their data? (Check the
   in-progress session first: it may have decided.)
3. **C:** the limits (requests per user, uploads, spending cap) and what the patient sees when one is hit.
4. **A4:** which encryption approach and library, written as an ADR first.
5. **F:** drop the MedlinePlus and stored-label enrichment from scope?
6. **B:** which email service sends alerts beyond a demo.
7. **Reviews:** teammate review of ADR-0049 to ADR-0061 (see `docs/handoff.md`).

## 6. What this document does not cover

Screens, the evaluation of prompts and models, deployment and hosting, and a re-run of the live Tier 1
safety eval. Nothing here changes any behavior.
