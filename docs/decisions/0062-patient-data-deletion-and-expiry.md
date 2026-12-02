# ADR-0062: A patient's data is deleted on request and 30 days after discharge, and finished aide invitations are purged

- **Status:** Accepted by the project owner's request to build the retention rule of ADR-0031.
  Teammate review is still needed.
- **Date:** 2026-12-01
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It builds rule 4 of ADR-0031 ("paperwork, profile, logs, and indexes are
  deleted 30 days after discharge or on request"), which had no code.

## Context

ADR-0031 promised that a patient's data is deleted 30 days after discharge or when they ask. Nothing
did it: the papers, profile, answers' logs, search indexes and the aide's email address stayed
forever. A security review (FIND-001) also found that an `Invite` row keeps an aide's email address
after the invitation is finished.

Two facts in the code shaped the design:

- `Patient.discharge_date` exists but **nothing writes it**. The date the papers state is read by the
  extraction into `ProfileVersion.discharge_date` (a `YYYY-MM-DD` string, or empty when the papers do
  not say).
- A `Patient` row is created only when someone first signs in. Deleting it would leave the owner with
  no patient to upload into.

## Decision

### What `delete_patient_data` removes (`app/jobs/cleanup.py`)

For one patient, in one database transaction: every row of every table that has a `patient_id` column
(children first, so the foreign keys hold), then the `Patient` row. That is: access (`PatientAccess`,
`AccessEvent`), invitations (`Invite`, which holds the aide's email), alert settings and events, jobs,
documents and pages, profile versions and items, the patient's reminder and visit plans, confirmation
history, missed-line warnings, retrieval state, chunks, `LLMUsage` and `QALog`.

After the commit it also removes the patient's folder under `storage/` (the PDFs and the search index,
only through `app/storage.py`) and every login session's short-term conversation about that patient.

- **Files are deleted after the commit, never before.** If the database work fails it rolls back and
  the files are untouched, so no row points at a missing file. If the files cannot be removed, the rows
  are already gone, so the result says `files_removed=false` with the error's type, and an ERROR is
  logged naming the patient ID and folder, so a person can remove it by hand. Running the function again
  for the same ID retries the files. `delete_patient_files` used to ignore removal errors; it now
  raises, so this can be seen.
- **Idempotent.** A second run finds no `Patient`, deletes no rows, creates no new patient, and still
  retries the files.
- **It returns counts and flags only** (rows per table, conversations dropped, whether the files went).
  Logs hold IDs and counts only, never text or an email address.

### What is kept, and why

- **`User` (the sign-in identity) and the person's login sessions.** The person can upload again.
  Their email and name stay, because they are the account, not the health record. (A person who wants
  the account itself gone is a different request, not built here.)
- **The aide's own `User` and their own patient**, which are not the deleted patient's data.
- **Public reference caches** (RxNorm, openFDA), which hold medicine names with no patient link.
- **`LLMUsage` and `QALog` rows are deleted, not anonymised.** They hold no text, but each is tied to
  a patient and a person and the time they used the app, which is information about them. The owner may
  decide to keep them with the IDs removed so spending can still be reported (ADR-0055); that is a
  separate change, because the cost report reads them per patient.

### A blank patient replaces the deleted one

In the same transaction the owner gets a new empty `Patient`, an `OWNER` access row and a
`PATIENT_CREATED` event, so they can still upload. Without it, an owner whose data was deleted would be
signed in with no patient, because the app only creates a patient at first sign-in. The new patient has
no discharge date, so it is never expired. A caller can pass `blank_patient=False`.

### Delete on request: `DELETE /patients/{id}?confirm=true`

Owner only (`app/jobs/cleanup_routes.py`). The role check runs first, so an aide gets 403 and a person
with no access gets the same 404 as for a patient that does not exist, whatever `confirm` says. Without
exactly `confirm=true` it answers 400 with a plain sentence and deletes nothing. It returns the counts.
An aide's access ends because their `PatientAccess` row is deleted: their next request for that patient
is a 404. The login cookie of the aide still works for everything else of theirs. There is **no button
in the UI yet**.

### Expiry: `expire_old_patients(db, settings, today)`

- **The date.** `Patient.discharge_date` when something has set it, otherwise the discharge date of the
  **newest confirmed** profile version. A draft's date is not used, because the patient has not agreed
  it is right, and a wrong date must never delete papers early. A missing, empty or unreadable date, or
  one so far out that adding the retention overflows, means **no date**.
- **No date means no expiry.** Such a patient is never deleted by this rule, and the count of those
  skipped is reported. A date is never invented, because deleting papers someone still uses is worse
  than keeping them a while longer. A person who never uploaded or confirmed anything keeps their empty
  record, which holds no health data.
- **The boundary.** With discharge date D and `patient_retention_days` N (default 30), the last day the
  data is kept is **D + N**; it is deleted from **D + N + 1**. So "day 30" is kept and "day 31" is
  deleted. Both sides are tested.
- **The guard on recent uploads (the owner's decision, 2026-12-01).** A discharge date comes from
  the model and the patient confirmed it, but a misread one that was confirmed by mistake would
  otherwise delete papers the patient uploaded last week. So a patient is expired only if **both**
  hold: (1) D + N is before today, as above, **and** (2) the newest `Document` of the patient was
  uploaded on a day U with **U + N before today**: day 30 after the upload is kept, day 31 is
  deleted, the same style as the discharge rule. The newest upload decides, so a patient who
  uploaded again is judged by the new upload. A patient with no document is kept ("when in doubt,
  keep"). The patients the guard held back are counted as `skipped_recent_upload` (in the result, the
  log line and the command's JSON). It reuses `patient_retention_days`; no new setting. The guard
  does **not** apply to `DELETE /patients/{id}`: that is the patient's own explicit choice.
- **Invitations.** `purge_old_invites` deletes finished invitations, for living patients as well, once
  they are older than `invite_retention_days` (default 30): accepted or cancelled ones by their creation
  time, and ones never accepted by the time they expired. A pending invitation that can still be
  accepted is always kept. This closes FIND-001. It lives in the cleanup module, so `app/auth/invites.py`
  is not changed.

### Running it

- `python -m app.jobs.cleanup` runs it once and prints the counts as JSON (exit code 1 if any files
  could not be removed).
- The backend can run it itself when `CLEANUP_INTERVAL_HOURS` is above 0: one daemon thread that runs at
  once and then every so many hours, and stops with the app. **The default is 0 (off)**, so nothing
  deletes by itself until the owner turns it on.
- New settings (in `.env.example`): `PATIENT_RETENTION_DAYS` (30), `INVITE_RETENTION_DAYS` (30) and
  `CLEANUP_INTERVAL_HOURS` (0). Retention must be at least 1 day, so a typo of 0 cannot delete everyone.

### A test that stops a table being forgotten

`tests/jobs/test_cleanup.py` reads `SQLModel.metadata` and fails, naming the table, if a table has a
`patient_id` column and is not in `PATIENT_TABLES`. A table without a `patient_id` must be in a short
allowlist in the test, with a reason.

## Alternatives considered

- **Keep the `Patient` row and only empty it.** It would keep the ID, the discharge date and the owner
  link, and the project's rule is to delete. A blank new patient gives the same result for the person
  with no leftovers.
- **Delete the files first.** A failure then leaves rows that point at missing files; the other order
  leaves only a folder to remove by hand, which is reported.
- **Sweep `storage/patients/` for folders with no `Patient` row.** It would also clean up after a
  failed file deletion or a race, but run against the wrong database (an empty one from another working
  directory) it would delete every patient's papers as "orphans". Not built; see below.
- **Judge only by the discharge date.** It was the first version. A wrongly confirmed past date
  would delete freshly uploaded papers on the next run, so the upload-age guard above was added.
- **Use the draft's discharge date when nothing is confirmed.** It would expire papers that were
  uploaded and never confirmed, but the date is unconfirmed model output, and a wrong one deletes early.
- **Write `Patient.discharge_date` when a profile is confirmed.** A cleaner source of truth, but it
  changes the confirmation flow, which this change does not touch.

## Consequences

- Deletion is permanent. The endpoint needs `confirm=true`, and expiry is off until
  `CLEANUP_INTERVAL_HOURS` is set or the command is run.
- A patient who confirmed a profile with no discharge date is kept indefinitely, until the date is
  known. The owner has not asked for an upload-date fallback.
- Because of the guard, the data of a patient who uploads papers is kept for at least N days after
  the newest upload, whatever date was confirmed. A patient who really was discharged long ago and
  uploaded their papers late is kept a little longer; that is the cost of not deleting early.
- **Known limits:** (1) a question or upload that is in flight while a patient is deleted can write a
  `QALog`/`LLMUsage` row or a file afterwards (those tables have no foreign key), and nothing sweeps it;
  (2) a failed file deletion must be finished by hand or by running `delete_patient_data` again for that
  ID; (3) alert emails written to the `outbox/` folder when SMTP is not set contain the aide's email
  address and are outside `storage/`, so they are not deleted; (4) denied-request `AccessEvent` rows
  written after a patient is deleted (IDs only) stay until the next deletion for that ID.
- **Decided by the owner, 2026-12-01:** keep deleting `LLMUsage` and `QALog` (not anonymised);
  leave orphan folders unswept; the guard above; the "Delete my data" button is built in a separate
  change.
- **Still open for the owner:** an upload-date fallback for patients with no discharge date; cleaning
  `outbox/`; and whether turning on the periodic run is part of the demo setup.

