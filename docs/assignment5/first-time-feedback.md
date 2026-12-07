# My first-time participant feedback review

I recorded feedback from someone with a UI background, no medical knowledge, and no previous
experience using AfterCare. They tested with synthetic discharge paper 2. Their feedback and its
recording limits are in [User 1's session notes](../assignment/user-sessions.md#user-1).

## What I changed

- I kept desktop navigation labels and the active-page indicator on one line. On narrower
  screens, a visible Menu opens the same page choices rather than squeezing the links together.
- I replaced the small upload-plus control with a drop area that says “Drop your PDF here” and
  a visible Browse files button. The one-PDF limit and existing file checks are unchanged.
- I checked sign-in readiness before displaying the Google action. The backend returns only a
  boolean, never credentials. If either Google credential is missing, the screen explains that
  Google sign-in is unavailable and points to the local test buttons when enabled. The actual
  Google connection still needs the project's credentials; I have not verified a successful
  Google OAuth session.
- I added “What are my medicines for?” to Summary. It shows exact original instructions and
  their page references when I can verify an explicit purpose in a supported medicine section.
  It makes no model call and uses no drug reference or general model knowledge.
- I keep a purpose unverified when it is absent, ambiguous, negated, in an unsupported format,
  or found only in inpatient history. I ask the patient to check their paper or speak with their
  care team or pharmacist. A disputed profile supplies no purpose information.

For paper 2, the displayed source sentences explicitly describe rivaroxaban, oxycodone and
docusate sodium. I did not infer purposes for acetaminophen, metformin or meloxicam from their
names, other medicines or diagnoses. The complete original sentences keep their dose limits,
qualifications and course details. The screen says these are the papers' words, not a new
instruction to take a medicine.

## What I checked

- **2,268 offline tests passed**, with seven existing SWIG warnings. Lint, formatting, source
  baseline, evaluation matrix and whitespace checks passed.
- Thirteen purpose tests cover the real paper 2 text, complete original quotations, explicit
  named-medicine links, negation, conflicting statements, unsupported section boundaries,
  injected instructions, profile-only text, disputed edits, unconfirmed medicines and patient
  separation. The Summary endpoint also returns paper 1's original-row purposes without model
  calls. Authentication and UI-client checks cover both missing credentials and the public
  readiness flag's boolean-only response.
- In an isolated browser, I used original paper 2 pages with a prepared confirmed test profile.
  This verifies display and source handling; it does not repeat live extraction or count as a
  participant confirming a new upload. I first completed the fixture's provenance flags rather
  than weakening the app's existing missing-history block.
- I opened Menu and reached Upload. Browse files opened the file picker and accepted paper 2.
  With the model disabled in that isolated check, the backend correctly refused extraction and
  the form recovered with Browse files enabled again. I did not claim a new successful
  upload-to-extraction journey from this check.
- At desktop width, all nine navigation links had the same top position and single-line height.
  At phone width, Menu remained visible, the page had no horizontal overflow and Browse files
  had a 48-pixel tap height. I inspected the upload screenshots and the paper 2 Summary display.
- I restarted the regular local app and verified its updated upload screen. The isolated
  test servers were stopped, and existing local patient data was preserved.

The new source is revision 17. I preserved revision 16 in `baseline-v16.json`; its earlier
six-medicine live result remains a revision 16 result. Earlier benchmark cases, prompts, model
settings and recorded live outputs were not rewritten to count this interface check as a new
model evaluation.

## My safety check

| # | Check | Result and evidence |
|---|---|---|
| 1 | Fixed emergency replies | PASS within offline scope: emergency gate regressions passed in the full suite. No new live classifier comparison was run. |
| 2 | Emergency wording | PASS: the fixed message and its bypass path are unchanged. |
| 3 | Classifier failure handling | PASS within offline scope: error/timeout regressions passed; classifier code is unchanged. |
| 4 | Question checks cannot be skipped | PASS: Ask gate/validator regressions passed. The new Summary display is a read-only original-text view. |
| 5 | Tools cannot write patient data | PASS: no tool gained write access; the new purpose reader only reads the current patient's confirmed document. |
| 6 | Agent limits | PASS within offline scope: existing limit/failure regressions passed; limits are unchanged. |
| 7 | Confirmation and patient boundaries | PASS: unconfirmed, disputed and different-patient checks passed for the new purpose display; existing schedule/calendar checks passed. |
| 8 | Doses and reminders | PASS: no new dose, timing or calendar calculation; original quotation text is retained. Existing stopped/as-needed calendar checks passed. |
| 9 | Unsupported clinical claims | PASS for the tested display cases: quotations come from original medicine sections, and missing or ambiguous purposes are withheld. Existing answer-validator regressions passed. |
| 10 | Ordinary-question escalation | N/A for the new display: it makes no safety-classifier call. Existing Ask regressions passed; a new live action-accuracy comparison was not run. |

## What remains

I have not recorded a repeat session with this participant, their rating, task timings or a full
five-task walkthrough. I do not count my technical checks as another external participant.
Google OAuth still needs its credentials and a successful end-to-end sign-in check. The purpose
reader supports the tested table and bounded prose formats; other layouts can remain unverified.
Exact quotations can still contain medical terms. These changes improve access to the explanation
without inventing a simpler medical interpretation that the papers do not support.
