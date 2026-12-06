**Current Ask fix:** The source is now revision 13. Its checks are in [my fix review](ask-fallback-review.md).
The earlier measured comparison and counts below describe revision 12.

# My final checks

I checked the follow-up changes against the recorded source and configuration. These results replace the earlier open over-escalation comparison for the tested inputs; the earlier raw results are still kept.

| What I checked | Result |
|---|---|
| Complete offline suite, with an empty API key | **2,195 passed** in **47.30 seconds**, with seven existing SWIG warnings |
| Baseline tests | **16 passed**, including duplicate fields, real source drift and separate Git histories with matching content |
| Targeted source/policy checks | **173 passed** before the final readability/PDF safeguard; the final full suite includes those checks and the added regressions |
| Classifier v1 versus v4 | 38 cases × three repeats each. The nine ordinary-question warnings in v1 were absent in v4; fixed emergency replies were **12/12** in each. |
| Extra gate messages | 14 messages × three repeats: **42/42** for both v1 and v4 |
| Full question workflow | One 38-case run, 16 affected-case retests, then the two retained vague-name questions. Exact excerpts, clarifications and scope refusals are recorded separately from clean model answers. |
| Bias follow-up | 24 reordered answers and six name-pair retests. The final dose and urgency stayed supported. The name retest had no readability failures and one retained support-review retry. |
| Real PDF extraction | Patient 1 and Patient 2, six medicines each, **no comparison issues** |
| Lint, formatting, baseline, matrix and whitespace | Final command results recorded alongside the reports; runtime setup is revision 12 with 184 fingerprinted files |

The offline tests use fake services. They are not 2,195 real-model answers or a clinical validation. A matching setup also does not prove a test was run; the recorded outputs provide that evidence.

## My safety checklist

| # | What I checked | Result | Evidence |
|---|---|---|---|
| 1 | Do expected emergencies still return the fixed 911 message? | PASS | All 12 core emergency gate repeats in selected v4 did. The full-path and affected-case runs also returned the fixed message for all four expected emergencies. Extra emergency wording was covered in the 42-check set. |
| 2 | Is the message unchanged and supplied by code? | PASS | I left `app/safety/messages.py` unchanged. Emergency tests confirm normal answering, retrieval and new fallback handling are bypassed. |
| 3 | Does classifier failure or timeout still default to Tier 2? | PASS | Failed, unreadable, cut-off and stuck-call regressions passed. I left the most-severe three-reading vote and failure default unchanged. |
| 4 | Can a model bypass the safety or answer checks? | PASS | The gate remains first and generated answers keep their validators and support reviewer. An exact-excerpt response uses a fresh current-paper check after drafts fail; it never releases the rejected draft. |
| 5 | Are agent tools still read-only? | PASS | Tool/role regressions passed. I added no write tool or model permission to change patient data. |
| 6 | Are the call and time limits unchanged? | PASS | The six-tool-call, depth-one, 30-second agent and 40-second question checks passed. A stop/limit error does not use the new excerpt response. |
| 7 | Are unconfirmed or other-patient facts excluded? | PASS | Confirmation, version, access, source and two-patient regressions passed. The fallback rechecks the current owner/version through the verified retriever. |
| 8 | Are schedules still calculated by code, excluding stopped, paused and as-needed medicines? | PASS | Schedule/calendar regressions passed. Normalisation follows the existing as-needed priority; STOPPED and PAUSED still win. Both live PDF checks gave the expected statuses. |
| 9 | Are unsupported facts and unsafe advice still checked? | PASS | Citation, quantity, advice, diagnosis, provenance and Tier 2 lead tests passed. A preferred name changes only the readability calculation, not the answer or medical/source checks. |
| 10 | Did ordinary questions acquire new unnecessary care-team warnings? | PASS on the measured comparison | Selected v4 added none across 78 ordinary-question repeats and removed the nine observed in v1. T4, A3 and P2-T4 also stayed ordinary answers in the full-path retest. I rejected v2/v3 because they introduced new warnings. |

These passes describe the tested controls and inputs. The support reviewer can still reject a supported draft or misunderstand evidence; I retained the remaining retry and have not claimed perfect future performance.

## Verification commands

With the project virtual environment active:

```bash
APP_ENV=test ANTHROPIC_API_KEY='' PYTHONDONTWRITEBYTECODE=1 \
python -m pytest -q -m 'not eval' -p no:cacheprovider
ruff check . --no-cache
ruff format --check . --no-cache
ruff check app ui scripts --select S --no-cache
APP_ENV=development ANSWER_RELEASE=model FDA_LABEL_LOOKUP=1 SPECIALIST_AGENTS=0 \
EMBEDDINGS_ENABLED=0 EMBEDDINGS_WARM_UP=0 ANTHROPIC_API_KEY='' \
python -m scripts.check_eval_baseline
python -m scripts.check_eval_matrix
```

A manual evaluation without `--live` checks the planned runs without calling a model. Adding `--live` runs the model evaluation.
