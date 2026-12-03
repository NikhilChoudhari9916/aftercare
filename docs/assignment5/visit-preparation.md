# Visit preparation and confirmed reports

I implemented the missing fifth use case under the existing memory, source and owner-access rules.
The UI is **Prepare for your visit** (`/visit-prep`), linked from Home and the patient menu.

## What is included

- Original visit quotations are shown only when their exact text (allowing PDF whitespace changes)
  is found on the original page in the current patient's document. Extracted visit fields are not
  rewritten into new clinical claims. Missing/unverified details get an explicit limitation.
- Saved visit plans are separately labelled patient choices, rather than document instructions.
- Symptoms, taken/missed doses and questions are explicit patient reports. Empty sections say no
  reports are recorded, without inferring absence of symptoms or perfect adherence.
- Reports stay outside retrieval, paper evidence, medicine answers, summaries and reminder maths.
- Each save requires a safety preview and a separate confirmation of the displayed entry. The
  signed, expiring preview binds text, time, category, medicine identity, patient, owner, version
  and correction revision. Changing anything invalidates it. Emergency guidance runs before any
  write and keeps the existing exact fixed message. Model failures retain care-team guidance.
- Corrections need a fresh preview. Concurrent/stale corrections are rejected. No model invents a
  report, diagnoses a symptom or decides how to catch up a missed medicine.
- Logging a dose selects a current confirmed medicine and records TAKEN or MISSED only. It never
  changes instructions, restarts a stopped medicine or recommends a catch-up dose.
- The device's timezone is used to interpret chosen report times; stored times are UTC. Future or
  timezone-less API inputs are rejected. The log is bounded by `MEMORY_MAX_ENTRIES` (300).
- New papers require confirmation. Earlier reports remain visible as history but are not silently
  reused in the new visit preparation. A report cannot be moved between versions/categories.
- Owner-only checks cover every endpoint. Strangers get 404, aides 403 and signed-out requests 401.
- Forget-one/forget-all require confirmation. Full patient deletion and existing 30-day cleanup
  include the new table. The cleanup schedule remains opt-in, as specified by ADR-0062.

## API and storage

`GET /patients/{id}/visit-prep`; `POST /patients/{id}/memory/preview`;
`POST /patients/{id}/symptoms|doses|questions`; `GET /patients/{id}/questions`;
`GET /patients/{id}/memory`; `DELETE /patients/{id}/memory[/{entry_id}]?confirm=true`.

A preview changes no report rows. Used confirmation IDs (no report text) remain until their
short expiry to prevent replay after corrections or forgetting. Expired IDs are pruned on saves,
and full patient deletion/retention removes them too. Forgetting reports removes their text; the
short-lived replay protection contains only IDs and expiry times.

A preview changes no report rows. The commit request supplies the reviewed entry and signed
`preview_token`; an optional `entry_id` corrects a report. All reads filter by patient ID before
selecting records. `PatientMemoryEntry` and `MemoryConfirmation` are new tables, so existing SQLite databases can use the
existing `create_all` startup path without changing an existing table's columns.

## Evidence and boundaries

`tests/memory/test_visit_prep.py` exercises VP-01/02/03 through the real API and SQLModel storage,
including exact source quotes, empty logs, dated reports, both dose statuses, new sessions,
confirmation binding/expiry, emergency no-write-before-confirm, outages, isolation, role expiry,
revocation, correction, deletion, retention and no console text. The UI client has separate wire
contract tests. Models and external services are fakes in automated tests.

The matrix remains planned; these checks do not establish live classifier accuracy, clinical
usefulness, demographic outcomes or five completed external-user sessions. No paid calls are
required to generate visit prep: it is deterministic. Reviewing free-text reports uses the existing
classifier in normal operation and can consume credits. API spending during implementation is $0.

This remains a synthetic-data course prototype. Reports are not field-encrypted; encryption before
real data remains a deployment prerequisite under ADR-0029. No retention worker is turned on by
this change. Earlier records are governed by the existing patient's retention rule; they do not
have a new independent expiry policy.

The prior baseline is preserved as `baseline-v2.json`. Revision 3 records the new application
fingerprint without changing the 38-case benchmark or claiming new live results.

## Browser checks (3 December 2026)

I used the real UI and API on isolated localhost ports 8081/8001, a throwaway SQLite database and
storage, the synthetic Patient 1 PDF, scripted extraction, an empty model API key and no FDA lookups.
I checked the original page-3 visit excerpt, empty sections, preview and disabled-until-confirmed
save, symptom save, correction without duplication, dose save, saved clinician question, explicit
dose-status selection and incomplete-form rejection. An urgent preview showed the exact fixed 911
message with no report write. A text-only correction preserved the exact stored timestamp.

I checked widths 375 and 1280 pixels: no horizontal page overflow. The temporary viewport override
was reset and the test tab closed. Both test processes were stopped; the normal ports 8000/8080
were not restarted. Screenshots were saved as local test artifacts. Browser guidance for ordinary
reports used the existing conservative service-unavailable Tier 2 fallback; I did not measure live
classifier quality or count this walkthrough as an external participant session.

## Security review of this change

I applied `.claude/skills/security-reviewer/SKILL.md` to the new routes and storage. Automated checks
include Ruff's security rules, role/isolation regressions and confirmation tamper/replay tests. I
manually checked owner checks before reads/writes, patient/version scoping, SQL parameterization,
plain-text UI rendering, expiry, concurrent correction and deletion. I fixed stale/altered
confirmations, replay after forget/correction and form changes while a preview is running. Used
confirmation IDs have a database uniqueness constraint so simultaneous uses cannot both commit.
No new dependency, secret, external messaging, public service or safety-rule change was introduced.

The review is scoped to this feature; it does not certify deployment security or replace the
remaining Assignment 5 red-team, ethics and external-feedback work. Final automated results are recorded below.


## Final verification

I ran the final offline suite on 3 December 2026: **2,093 passed**, seven existing SWIG
warnings, 45.86 seconds. The focused memory/cleanup/client run passed **94 checks**. Ruff lint
(including security checks) and formatting passed (267 Python files). Baseline revision 3 and
matrix validation passed: 171 frozen application/input files, 38 unchanged core cases, 34
supplemental scenarios and four demographic pairs. All five use cases are implemented; this is
availability, not a claim that all live/user evaluations have passed. A changed-file credential
pattern scan and `git diff --check` passed. The scope review found and fixed confirmation replay
and concurrent/stale correction issues before any commit.

I kept `baseline-v2.json` byte-for-byte identical to Task 2's committed baseline. No commit, push,
main-branch change or paid model call was made. Temporary test servers were stopped afterward.
