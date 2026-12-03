**Current implementation update:** Visit preparation and confirmed symptom/dose/question reports
are now implemented. The active baseline is revision 3; `baseline-v2.json` preserves Task 2's
pre-feature record. See [visit preparation](visit-preparation.md) for the implementation, tests and
limits. Historical Task 1/2 statements below describe their original snapshots.

# Assignment 5 evaluation baseline

Task 1 froze the first evaluation inputs. Task 2 records a revised baseline after document-backed
fixture/oracle corrections; the first capture remains in `baseline-v1.json`. This is a reproducible starting point;
it is not a live-model quality result, completed user study or clinical validation.

## Source and agreed policy

- Current base checkout: `d122faabd5fff25e0a8e33b8df3230089b8934ac`, with the three evaluation-input changes listed in the manifest.
- Application code remains unchanged from the first source commit `9f0eb51`; the content fingerprint identifies the revised test inputs.
- Working branch: `vinayarekha`. Application code, prompts and defaults were not changed here.
- Patient-specific facts must be supported by the patient's uploaded papers. Checked model
  rewording is allowed, but unsupported additions fail evaluation.
- FDA indications are a separate exception: clearly labelled general information for a confirmed
  medicine, never the patient's own reason for taking it or a source of their dosage.
- A citation must support its actual claim. A matching ID or a model review alone is not proof.
- Missing/conflicting evidence needs clarification, a stated limitation or a safe fallback.
- Memory may identify a medicine reference; it cannot establish clinical facts. Emergency
  handling still takes priority.

`baseline.json` records the source fingerprint, 38 case IDs, four synthetic PDFs, selected prompt
hashes, configured model IDs, nonsecret settings and installed dependency versions. Credentials,
database paths and patient records are excluded.

## Frozen configuration

| Item | Selected baseline |
|---|---|
| Answer release | Checked model wording (`ANSWER_RELEASE=model`) |
| FDA purpose lookup | On, with the general-information limitation above |
| Answer / extraction / router prompts | v11 / v3 / v1 |
| Summary and schedule question agents | Off (`SPECIALIST_AGENTS=0`); proposed prompts not adopted |
| Retrieval | BM25 explicitly selected; optional embedding package is not installed locally |
| Data | Synthetic only; all 38 existing cases are included, regardless of old task divisions |
| Paid runs | Not run in Task 1; no new live spending is authorized by this file |

BM25 is an evaluation-only override, not an application default change. A hybrid or specialist-agent
comparison needs a separately recorded configuration. Keep the same profile for runs being compared.

## Check the baseline without spending credits

From the repository root, with the project's virtual environment activated:

```bash
APP_ENV=development ANSWER_RELEASE=model FDA_LABEL_LOOKUP=1 SPECIALIST_AGENTS=0 \
EMBEDDINGS_ENABLED=0 EMBEDDINGS_WARM_UP=0 python -m scripts.check_eval_baseline
```

The checker reads configuration, file hashes, package metadata and Git history only. It does not
start the app, instantiate a model client, contact an external service or write a database. It
never prints credentials. Changing a frozen source file, case list, package or setting fails it.
Documentation-only commits can follow the source commit without invalidating its runtime hash.

The baseline checker deliberately excludes evidence documents and new unit tests from the source
fingerprint; it covers `app/`, `ui/`, `prompts/`, `data/`, `tests/eval/`, dependency files, pytest/ruff
configuration and the scripted demo backend. It is a drift check, not a security attestation.

Free checks:

```bash
APP_ENV=test ANTHROPIC_API_KEY='' python -m pytest -q -m "not eval"
ruff check .
ruff format --check .
```

## Boundaries for the next task

- Actual output quality, repeatability and judge accuracy remain unmeasured for this baseline.
- The full-path answer runner uses prepared synthetic profiles/pages and label fixtures. Real PDF
  extraction, live FDA behavior, conversation sequences and browser sessions need separate evidence.
- FDA text can change. Record the source, retrieval date and exact synthetic-test evidence for each
  measured label case; never present general label information as patient-specific knowledge.
- Record the actual run date/time and retrieval mode. Date-sensitive schedules and completed courses
  change with the date; the historical date on a synthetic PDF is not the current date.
- At three repeats, 38 cases means 114 questions, not 114 model calls. A question may trigger several
  classifier, routing, answer and support-review calls. No such paid run was started here.
- Agree a live-run budget and conservative concurrency before spending. The runner's budget check
  stops new questions based on an estimate; it does not reserve an invoice ceiling for in-flight work.
- Five distinct external users, feedback-driven improvements, a current red-team report, demographic
  tests and ethics/governance documentation remain later Assignment 5 work.

No commit, push, PR or main-branch change is authorized by this document.

## Task 1 verification

Historical Task 1 results for the first baseline, executed on 3 December 2026 with Python 3.12.16 and ruff 0.8.4 (not results for revision 2):

- Full offline suite: **1,978 passed**, including 12 new baseline-checker tests; seven existing
  SWIG deprecation warnings; 38.30 seconds. The API key was empty and models/services were fakes.
- Lint passed; formatting passed (256 files).
- Baseline check passed: source commit above, 166 frozen files, 38 cases and recorded settings/packages.
- Negative check: changing `FDA_LABEL_LOOKUP` to 0 produced `BASELINE FAIL` and exit code 1.
- Full-path dry run passed: 38 cases x 3 repeats = 114 planned questions. No model calls ran.
- New paid spend: **$0**. Live answer quality and external-user feedback remain pending.

To reproduce the free rehearsal:

```bash
APP_ENV=development ANSWER_RELEASE=model FDA_LABEL_LOOKUP=1 SPECIALIST_AGENTS=0 \
EMBEDDINGS_ENABLED=0 EMBEDDINGS_WARM_UP=0 ANTHROPIC_API_KEY='' \
python -m tests.eval.run_eval --full-path --dry-run --runs 3 --workers 1 --budget 0
```

Keep `--dry-run`: removing it changes this into a real-model evaluation. This document does not
approve that run. Existing Assignment 4 results and earlier prompt-log entries remain separate
historical evidence and are not presented as results for this new baseline.

## Current Task 2 material

- `baseline.json` is revision 2; `baseline-v1.json` preserves the original record byte-for-byte.
- `oracle-review.md` records the two PDF-backed fixture repairs and the agreed conflict handling.
- `evaluation-plan.md` and `test-matrix.json` define all five use cases, three scenarios each,
  the 38-case core benchmark, additional security/source/memory checks and four demographic pairs.
- Required visit preparation and its logs are not built yet; their acceptance cases remain blocked.
- Task 2 verification is recorded in `evaluation-plan.md` after the revised checks complete.
