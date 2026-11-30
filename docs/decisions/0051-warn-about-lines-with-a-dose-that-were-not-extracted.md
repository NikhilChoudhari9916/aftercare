# ADR-0051: Warn about lines with a dose that were not extracted

- **Status:** Accepted by the project owner's request, 2026-11-29. Teammate review is still needed.
- **Date:** 2026-11-29
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It adds a step to the upload pipeline in CLAUDE.md section 4.

## Context

The quote check proves that everything extracted is really in the papers. It cannot notice
something that was **left out**. The confirmation screen shows only what was extracted, so if the
model skips a medicine the patient may never know. The Summary, the schedule and the calendar
would then quietly lack it. Nothing in the app caught this.

## Decision

After extraction, plain code (no model, no cost) looks for lines in the papers that mention a dose
which no extracted item accounts for, and warns the patient. It is a **warning only**. It never
adds, removes or changes an item.

**How it finds lines** (`app/extraction/missed_lines.py`)
- A dose is a number and a unit: mg, mcg, mEq, units, IU, mL, puffs or drops. Lab values such as
  "110 mg/dL" and weights do not count.
- A medicine table is read **row by row** (PyMuPDF's table finder), so the several lines of one
  row are judged together. A row is accounted for if it names an extracted medicine or one of its
  other names, or overlaps an extracted item's quote.
- Other text is read **sentence by sentence**, and each dose is tied to the one to three words
  just before it. This matters because one sentence can name two medicines ("Stop meloxicam 15 mg
  while taking rivaroxaban"): the covered one must not hide the missing one. A dose with no word
  before it that could be a name is left alone.
- A diet limit, warning or note that has its own item accounts for its own line. A medicine's
  quote does not, for the same reason.
- Text under a "hospital course" heading is skipped: it describes the stay, not what to take at
  home.
- At most 10 lines are kept. More than that is noise, not a warning.

**What the patient sees and must do**
- **Confirmation screen:** a card, "We may have missed something", with each line (page and the
  papers' own words) and a box, "I looked at these lines in my papers". **The patient must tick the
  box before Confirm works.** The backend enforces this too (a 422 with a plain message), so the
  screen cannot be bypassed.
- **Summary page:** the same lines stay as "Lines to double-check", for the owner and an aide, so
  a missed medicine is not forgotten once the patient has confirmed.
- The wording says "may": the check can be wrong. It sends the patient to the pharmacist or care
  team, and never says whether something is a medicine.

**Where it is stored.** A new table, `PossibleMissedLine` (patient, version, page, excerpt,
acknowledged). It holds patient text, like `ProfileItem`, so it is never logged. A new table, not a
new column, because the app has no migrations and a new column would break existing databases.
**No patient-data deletion routine exists yet. When one is built, it must delete this table too.**

**Cost and safety of the check itself.** Finding tables takes about 0.7 seconds for each page that
contains a dose, so a three-page paper adds about 2 seconds to the background upload job. Pages
with no dose are skipped. If the check fails, the error is logged (no patient text) and the upload
goes on with no warning, because a warning must never fail an upload.

## Alternatives considered

- **A model second pass** ("list every medicine in this document"). Stronger, but it costs a model
  call on every upload and needs its own prompt and evaluation. Not now; it is the next step if
  this check proves too noisy on real papers.
- **Warn without requiring the tick.** The owner chose to require it.
- **Show it on the confirmation screen only.** The owner chose to keep it on the Summary too.
- **A manual "add medicine" form** so the patient can fix a miss. The owner wants it, later.
- **Match lines by quote overlap alone.** Table rows would be flagged on every row, because an
  extracted quote covers only one line of its row.

## Consequences

- **First real-model run (2026-11-29, four test PDFs, 12 extractions):** the warning flagged no line in any run, so it raised no false alarm on a real, correct extraction. The model also left out no medicine, so the warning's catching of a real omission has been shown only by the leave-one-out tests.

- A medicine the model skipped is now visible to the patient, and to the caregiver, in most cases.
- **Limits, measured on four test papers only:**
  - It sees only lines with a number and a unit. "Insulin as directed" is not caught.
  - A drug given only in the hospital, with a dose, outside a "hospital course" heading, can be
    flagged wrongly. The wording says "may".
  - On the four test PDFs, all 21 medicines left out one at a time were flagged, and a correct
    extraction raised no flag. Real papers will vary.
- Patients can still confirm, and no medicine is added automatically. Until the manual form
  exists, the warning points the patient to the pharmacist or care team.
- The extraction prompt, the schema, the safety gate and the output validators are unchanged.
