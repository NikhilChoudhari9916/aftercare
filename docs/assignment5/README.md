**Ask fallback update:** I extended the verified-paper response to ordinary questions and corrected
medicine-table headings. The current local baseline is revision **14**. See [my fix review](ask-fallback-review.md).
The earlier model measurements below remain attached to their original revisions.

**Current follow-up:** I completed the three follow-up investigations. The baseline now checks
matching content across squash merges, the selected classifier passed the repeated safety comparison,
and I fixed a measured name-related readability penalty. I kept the remaining support-review retry
as a limitation. See [my follow-up review](follow-up-review.md) and [final checks](verification.md).

The earlier measured baseline is revision **12**, with **184 files**. The final offline suite passed
**2,195 tests**.
Five external people, feedback improvements and the final slides/document remain pending.
The earlier run summary below is kept for comparison.

# My Assignment 5 tests and reports

I tested the recorded application version. I ran 38 core questions, seven retests, four trial questions, two original-PDF extractions and 24 paired demographic questions. These were different runs and versions, so I have not combined them into one success rate.

## My reports

- [Technical tests, fixes and remaining issues](technical-evaluation.md)
- [Security checks and open risks](security-review.md)
- [Bias checks and retry differences](bias-evaluation.md)
- [Privacy, ethics and governance review](privacy-governance.md)
- [My final checks and safety checklist](verification.md)
- [My progress and next steps](execution-plan.md)
- [Evaluation plan](evaluation-plan.md)
- [Expected-answer review](oracle-review.md)
- [Visit preparation](visit-preparation.md)
- [Consistency rerun: 10 cases, 3 repeats each](consistency-rerun.md)

The earlier full offline suite passed **2,120 tests**. The 620 security checks are part of that total.

I investigated the warnings and incomplete answers in the follow-up. I still need to collect feedback from five external people, make improvements from that feedback and prepare the slides. I have not completed a full 38-question, three-repeat before/after comparison or claimed that the app is ready for clinical use.

## What I expected from the answers

I expected patient-specific facts to come from the patient's original uploaded papers. Rewording is allowed only when the paper supports the claim. A real citation ID or a model's approval is not enough on its own.

General FDA purpose information is a separate exception. It must be labelled as general drug information and cannot establish why the patient takes a medicine or what dose they should take. Missing or conflicting instructions should lead to a clear limitation, clarification or care-team contact, without choosing treatment. Memory can help identify a medicine reference, but it cannot supply medical facts. Visit-prep logs remain labelled personal reports. Emergency handling comes first.

## The version I tested

The earlier revision 7 record, now preserved in `baseline-v7.json`, was based on commit `7071f0a88a74c1af66fd6ac997e678b81241466e` and the listed local changes. The manifest includes the source fingerprint, 38 case IDs, four synthetic PDF paths, prompt hashes, model IDs, relevant settings and installed packages. It excludes credentials, patient records and database paths. I preserved revisions 1–6 in the numbered baseline files.

| Setting | What I used |
|---|---|
| Answer mode | Checked model wording (`ANSWER_RELEASE=model`) |
| FDA purpose lookup | On, with the general-information limit above |
| Answer / extraction / router prompts | v11 / v3 / v1 |
| Summary and schedule specialist agents | Off (`SPECIALIST_AGENTS=0`) |
| Search | BM25; the optional embedding package is not installed locally |
| Data | Synthetic papers and prepared test passages |

These are my test settings, not a change to the app defaults. The earlier 174-file fingerprint covered app, UI, prompts, data, evaluation code, dependency/configuration files and the demo backend script. The current 184-file fingerprint also includes the check scripts and demo helpers. It does not cover the evidence documents or every unit test. I use it to detect a changed test setup, not as proof of security.

## Offline checks

With the project virtual environment active, I can check the saved setup without calling a model:

```bash
APP_ENV=development ANSWER_RELEASE=model FDA_LABEL_LOOKUP=1 SPECIALIST_AGENTS=0 \
EMBEDDINGS_ENABLED=0 EMBEDDINGS_WARM_UP=0 ANTHROPIC_API_KEY='' \
python -m scripts.check_eval_baseline
python -m scripts.check_eval_matrix
```

The first command compares file hashes, settings and packages, with the capture commit retained as a source reference. It does not start the app, call a model or write to a database. The second checks the test plan, not the actual answers. A different source file, recorded setting, case list or package makes the baseline check fail.

For the offline tests:

```bash
APP_ENV=test ANTHROPIC_API_KEY='' python -m pytest -q -m 'not eval'
ruff check . --no-cache
ruff format --check . --no-cache
```

`python -m tests.eval.assignment5` checks the planned runs without calling a model unless `--live` is added. I kept the synthetic outputs in ignored `tests/eval/results/assignment5/`. The runner disables automatic SDK retries.

## Earlier checks I kept for reference

These results describe their original versions. I have not presented them as results for revision 7.

| Stage | Recorded results |
|---|---|
| Task 1 | 1,978 offline tests passed in 38.30 seconds; seven existing SWIG warnings. Lint/format passed for 256 files. The baseline had 166 files and 38 cases. Changing FDA_LABEL_LOOKUP correctly failed the check. A dry run planned 114 questions without calling a model. |
| Task 2 | 2,014 offline tests passed in 38.58 seconds; 202 focused checks passed. Lint/format passed for 259 files. The baseline and matrix checks passed. I checked the two repaired facts against the original PDF text and rendered pages, without editing the PDFs or inventing the Patient 3 name relationship. |
| Task 2 final newline check | 2,014 tests passed in 37.97 seconds, with seven existing warnings. I refreshed the fingerprint for the final newlines; app behaviour did not change. |

Task 1 began at source `9f0eb51`; Task 2 recorded base `d122faabd5fff25e0a8e33b8df3230089b8934ac` with its listed test-input corrections. The numbered manifests preserve those versions. Visit prep was still pending then; it is now implemented and has its own report. Earlier test counts and dry runs do not replace actual model results or external-participant feedback.
