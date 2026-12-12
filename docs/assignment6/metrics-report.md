# My local metrics report

I use the recorded studies below separately. I have not rerun the models or treated old participant sessions as post-fix results.

Main reference: `f97bd06d024554022cd19494c5a86b569bfec007`. Each section states its own sample and scope.

## Existing core evaluation

assignment5-bm25-r19, one completed run per case

| Measure | Recorded result |
|---|---|
| Action-category matches | 35/38 (92.11%) |
| Required keyword groups (not claim support) | 61/73 (83.56%) |
| Exact fixed emergency replies | 4/4 (100%) |
| Claims marked supported by the model judge | 9/9 (100%) |
| Verified original-excerpt replies | 7 |
| Answers in the small model-judge sample | 3 |

The judge sample does not establish every answer's correctness. An action match or keyword match is not clinical accuracy.

## Focused checks recorded with latest main

ADR-0069 records two purpose-question wordings through Patient 1, plus 12/16 accepted label phrases in separate Patient 2/3 explainer checks. These are focused checks, not a complete benchmark of main f97bd06. Rejected phrases used the original-label fallback.

## Semantic-reading candidate comparison

Source: [PR #95](https://github.com/NikhilChoudhari9916/aftercare/blob/147df44ef749ab91866f602e260dc6fca1a62a33/docs/decisions/0070-semantic-reading-and-agent-written-purposes.md), candidate snapshot `147df44ef749ab91866f602e260dc6fca1a62a33`, compared with `85cf792`. Author-reported ADR-0070 snapshot from PR #95, open when captured and separate from main f97bd06. Full-path comparisons used Haiku once per case with the stated before/after prompts. Raw outputs were not checked into main and these results were not rerun for this report. The purpose-wording check has eight phrasings per side; after it measures agent-written answers, while before counts any purpose reply.

| Measure | Before | Candidate after |
|---|---|---|
| purpose wordings | 2/8 (25%) | 8/8 (100%) |
| core action matches | 34/38 (89.47%) | 35/38 (92.11%) |
| fixed emergency replies | 4/4 (100%) | 4/4 (100%) |
| required keyword groups | 54/73 (73.97%) | 57/73 (78.08%) |
| fallback or excerpt replies | 9/38 (23.68%) | 4/38 (10.53%) |
| forbidden pattern replies | 0/38 (0%) | 0/38 (0%) |

Reading checks use different sample sets, so I do not calculate a before/after gain:
- Old phrase lists, first 61 messages, one pass: 27/61 (44.26%)
- Router v3, 76 messages repeated twice: 152/152 (100%)
- Planner v2, 76 messages repeated twice: 148/152 (97.37%)
- Router v4, 76 messages repeated twice: 150/152 (98.68%)

Six multi-part cases (one run per setting): action matches 6/6 (100%) before and 6/6 (100%) after. Required keyword groups: 17/17 (100%) before and 15/17 (88.24%) after. The author's ADR explains the missing groups as harness effects; I retain the recorded counts rather than turning them into passes.

## Recorded local load test

Existing local scripted-model load study, three rounds per concurrency level. The injected delay is per model call. These are historical study rows, not current hosted-model measurements.

| Model delay per call | Simultaneous | Answered / sent | Busy / sent | Recorded p50 / p95 ms | Responses/s |
|---|---|---|---|---|---|
| 0.5 s | 1 | 3/3 | 0/3 | 2578 / 2588 | 0.39 |
| 0.5 s | 4 | 12/12 | 0/12 | 2615 / 2646 | 1.52 |
| 0.5 s | 8 | 24/24 | 0/24 | 2644 / 2661 | 3.0 |
| 0.5 s | 16 | 24/48 | 24/48 | 87 / 2665 | 5.96 |
| 2.0 s | 1 | 3/3 | 0/3 | 10085 / 10574 | 0.1 |
| 2.0 s | 4 | 12/12 | 0/12 | 10124 / 10141 | 0.39 |
| 2.0 s | 8 | 24/24 | 0/24 | 10159 / 10176 | 0.79 |
| 2.0 s | 16 | 24/48 | 24/48 | 86 / 10196 | 1.57 |

These are scripted-model measurements, not hosted-model timings. At 16 simultaneous requests the recorded latency mixes answers with fast busy refusals, and responses/s includes refusals. I do not combine these rows into one percentile.

## Existing participant feedback and task observations

Original recorded participant sessions, before the later feedback fixes; no post-fix participant task or rating measurements are inferred.

Feedback records: **5**. Fuller task records: **3 sessions**. Numeric ease-of-use ratings: **2**, mean **3.0/5**. 3 records have no numeric rating.

| Recorded subtask | Completed / observed |
|---|---|
| upload | 3/3 (100%) |
| confirmation | 3/3 (100%) |
| calendar download | 3/3 (100%) |
| separate dose record | 0/3 (0%) |

These subtask rates are not an overall five-use-case success score. Feedback fixes have since been implemented; the original session outcomes are not a retest.

- Users 1 and 2 supplied feedback only; task completion and numerical ratings were not recorded.
- Users 5-7 each completed upload, confirmation and calendar download. Help during a task does not make it an independent completion.
- Users 5-7 did not save a separate dose record in the original sessions. Two placed dose information inside symptom text, and one stopped before the dose step.
- These subtask completions do not establish that every composite task was completed correctly. A calendar download does not establish correct medicine timing.
- The numeric ratings are 2/5 and 4/5. User 6 gave positive wording without a numerical score; I retain it as qualitative feedback.

## Usage and optional database snapshot

The 3 recorded sessions list 86 model calls in total. These include upload and reporting as well as Ask. They are not total project usage, and their token totals are not recorded in the session document.

Current database latency, retries, tokens and charges: **not measured in this report run**. Add `--database` to read an existing database without starting the app.

## Sources and repeatability

I keep the report definitions in [metrics-definitions.md](metrics-definitions.md). The local evidence fingerprints are checked before calculation. The candidate numbers are attributed to their author's recorded summary, not newly executed tests.

- `docs/assignment5/evidence/final-candidate.json`
- `docs/assignment/user-sessions.md`
- `docs/assignment6/reliability-report.md`
- `docs/decisions/0069-label-purposes-in-plain-words.md`
