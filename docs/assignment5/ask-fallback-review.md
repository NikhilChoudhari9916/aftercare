# My Ask fallback and medicine-table checks

I reproduced two gaps: ordinary follow-up questions had no original-paper fallback after both drafts failed, and Patient 1's medicine table was split under a `Sig: 20 mEq` heading. The earlier fallback covered named medicines and urgent warnings, so I extended it rather than adding another answer path.

## What I changed

- I allow ordinary questions to use a relevant, verified original-paper passage after both generated drafts fail. I select the eligible passage sharing the most meaningful question words, instead of the first matching passage.
- I keep the whole passage, its original page and its citation. Rejected draft text is never used. Missing medicine purposes still need an explicit purpose in the paper; hospital-course/history, injected, unrelated and unverified passages remain excluded.
- I keep medicine-table column labels and `Sig:` lines from becoming section headings. The first medicine row still starts its own chunk, preserving existing retrieval behaviour.
- I refresh an already-indexed table with those legacy headings through the existing confirmation-aware indexer. The refresh is limited to the current patient and does not edit their uploaded paper or confirmed information.

The gate, validators, prompts, medicine instructions and benchmark questions are unchanged. A verified excerpt is a quoted source response, not a clean generated-answer pass. Word overlap helps select a passage; it does not prove that the passage fully answers every part of a question.

## Examples I checked

| Question or issue | Earlier behaviour | Behaviour after the fix |
|---|---|---|
| Follow-up appointment after two rejected drafts | Generic refusal | A whole verified follow-up passage, with its original page and citation |
| Fluid limit and daily weight questions | No ordinary-question excerpt fallback | Relevant original words, preserving limits and qualifications |
| Two passages mentioning the same medicine | The first eligible passage won | The passage matching more of the question wins |
| Patient 1's medicine table | Column labels and a `Sig:` line became headings | All table chunks retain `Your medicine list` |
| An existing index with the old heading | Old label remained | Only that patient's approved index is rebuilt; the next search reuses it |

I exercised the question graph with scripted failed drafts and the real retrieval/verification code. I also checked the original synthetic PDF text. These are offline regression checks, not a new live-model evaluation or new external-participant sessions.

## Verification

- The full offline suite passed **2,210 tests**, including **15 new regression checks**, with seven existing SWIG warnings.
- Lint, formatting, security lint, baseline, matrix and whitespace checks passed.
- The legacy retrieval comparison stayed at **23/26**, with the same misses before and after: M1, M2 and M4. This fix does not establish better paraphrase retrieval.
- I reproduced seven failing checks before the implementation and kept the existing retrieval and safety assertions intact.

### Safety checklist

| # | What I checked | Result | Evidence |
|---|---|---|---|
| 1 | Expected emergencies return the fixed message | PASS, offline | Gate, keyword-case and question-workflow emergency regressions passed. |
| 2 | The emergency message still comes from code | PASS | The message and gate files are unchanged; the emergency path bypasses answering. |
| 3 | Classifier errors and timeouts default to Tier 2 | PASS, offline | Existing failure, timeout and question-deadline regressions passed. |
| 4 | The gate and validators remain mandatory | PASS | The graph and validators are unchanged. The new response uses only current verified original passages after failed drafts. |
| 5 | Agent tools cannot write patient information | PASS | No tool or permission changed. The existing patient-scoped indexer refreshes derived search chunks; it does not edit papers or confirmed information. |
| 6 | Tool, depth and time limits remain enforced | PASS, offline | Existing tool-limit and timeout regressions passed. The new fallback still does not run for a limit or model-error stop. |
| 7 | Unconfirmed and other-patient information is excluded | PASS, offline | Confirmation, original-evidence and two-patient tests passed. The new legacy-index check also confirms the other patient's index is untouched. |
| 8 | Schedules remain code-built and exclude stopped/paused/as-needed items | PASS, offline | Schedule and calendar regressions passed; their implementation is unchanged. |
| 9 | Unsupported generated claims and unsafe advice remain blocked | PASS, offline | Grounding, citation, advice, purpose, quantity and Tier 2 contact checks passed. Rejected drafts are never quoted. |
| 10 | Ordinary questions do not acquire a new care-team escalation | PASS, offline | Ordinary fallback regressions remain Tier 3 without a new care-team lead; urgent fallback retains its existing contact line. The classifier and keyword rules are unchanged. |

These are offline checks with scripted model responses. I did not rerun the live classifier comparison or claim that a quoted passage fully resolves every question. The existing support-review and retrieval limitations remain documented.

## Baseline scope

I preserved revision 12 unchanged in `baseline-v12.json` and prepared revision 13 for this local source. Earlier real-model measurements remain linked to their original revisions. PR 61 is not part of this snapshot; a final shared snapshot must reflect whichever combined code is selected.
