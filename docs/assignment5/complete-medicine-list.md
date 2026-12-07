# My complete medicine-list fix

I checked the latest main branch and included its merged visit-preparation form improvements. I kept the earlier live retest and its actual four-of-six response unchanged as historical evidence.

## What I changed

- I recognise a plain pills-list request followed by the limited courtesy phrase “Can you remind me”. This connects the reported wording to the existing original-table completeness check.
- I do not discard additional symptom, dose-change or reminder-setting instructions. Those requests keep the normal safety and answering workflow.
- If a generated list leaves out a medicine or its drafts fail, the existing fixed list now supplies all verified original entries. Stopped entries remain visibly marked STOPPED. The answer says the uploaded list includes them; it does not tell someone to take every entry.
- I return a separate original-row evidence passage for each fixed-list citation, so the interface can display the actual source words for all six entries.
- I strengthened the original-PDF regression to require all six medicines and every original row, replacing its earlier allowance for a partial excerpt.

The safety gate, validators and prompts are unchanged. The original-row reader still refuses an incomplete or unrecognised table and still checks the current confirmed patient/version. No external source supplies a medicine fact.

## Verification

- The combined offline suite passed **2,247 tests**, with seven existing SWIG warnings. It includes the new list checks, the stronger six-row original-PDF test and the merged visit-preparation UI checks.
- Lint, formatting, security lint, baseline, matrix and whitespace checks passed.
- I reran the exact question “What are my pills. Can you remind me” through the authenticated real HTTP backend with real models. It returned HTTP 200, Tier 3 and **all six original medicine entries**, with **six citations and six original-row evidence passages**. Amlodipine remained marked STOPPED.
- I independently matched each returned row to its original PDF page. The generated drafts still failed citation, length and readability checks; the final complete reply came from the existing fixed original-list path. I have not called it a clean generated-answer pass.

The [saved live response and source rows](evidence/complete-medicine-list.json) preserve the actual completed result. This was one focused question using the prior verified synthetic extraction; I did not repeat upload/extraction, add an external participant or claim repeated-run stability. The earlier four-of-six result remains unchanged in the earlier evidence file.

### Safety checklist

| # | What I checked | Result | Evidence |
|---|---|---|---|
| 1 | Fixed emergency response still takes priority | PASS, offline | All existing emergency regressions and the new list-plus-chest-pain check passed. |
| 2 | Emergency words still come from code | PASS | Safety messages and gate files are unchanged. |
| 3 | Classifier failure and timeout default to Tier 2 | PASS, offline | Existing safety and deadline regressions passed. |
| 4 | Gate and validators remain mandatory | PASS | Only list recognition and source-row evidence changed; generated drafts still pass through the existing checks. |
| 5 | Agent tools stay read-only | PASS | No tool or permission changed; the list is read from this patient's original table. |
| 6 | Tool, depth and time limits remain intact | PASS, offline | Configuration and existing limit tests are unchanged and passed. |
| 7 | Unconfirmed, disputed and other-patient information stays excluded | PASS, offline | Original-table completeness, edit-conflict and patient-isolation regressions passed. |
| 8 | Schedules remain code-built and exclude stopped/paused/as-needed items | PASS, offline | No schedule or calendar code changed; the full suite passed. The list itself keeps the original STOPPED marker. |
| 9 | Unsupported generated claims and unsafe advice remain blocked | PASS, offline and focused live check | Failed generated drafts were retained as failures; the final reply used complete original rows. Additional clinical clauses are not discarded by the new wording matcher. |
| 10 | No new ordinary-question escalation | PASS, offline and focused live check | The focused real list request stayed Tier 3; ordinary-question regressions passed. The classifier and keyword rules are unchanged. |

These checks cover the listed inputs and controls. They do not establish clinical safety or eliminate the existing reviewer limitations.

## Main and interface check

Main includes the visit-preparation form from PR 79: visible report-type buttons, clearer taken/missed-dose wording, the optional-time explanation, Review report and Clear form buttons, and a bordered preview. Its CI passed. I also restarted the local app and checked the merged screen in the browser using Sam with the previously verified synthetic Patient 1 fixture. The report-type buttons were visible, choosing the taken/missed option showed the medicine and status controls, the optional-time hint was visible, and Clear form removed unsaved text. I did not submit a report during this interface check. Alex's data was left unchanged. The preview-heading change is covered by the merged code and automated checks; I did not claim a new preview/save session.

I preserved main's revision 15 unchanged and prepared revision 16 for the combined local source. The original live retest remains a separate earlier measurement.
