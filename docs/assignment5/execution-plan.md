# My Assignment 5 progress — 3 December 2026

I worked through the technical tests, security checks, bias checks and privacy review in that order. I recorded this progress before committing. I made no changes to main. I am keeping the five external-participant sessions and slides for the next stage.

| Task | What I completed | What is still open |
|---|---|---|
| 1. Technical tests and fixes | I ran four trial questions, 38 core questions, seven retests and two original-PDF extractions. I also checked a real FDA-purpose lookup and the five use cases through offline tests. I fixed the demo reminder error, the medicine-history/list gap and the wrongly rejected written pain instruction. | Four questions still return incomplete fallbacks, three add unnecessary care-team warnings, and one unit explanation is incomplete. I also recorded a missing Xarelto reference in a test passage and three medicine-status differences. I have not completed a full 38-question, three-repeat before/after comparison. |
| 2. Security | I ran 620 security tests, code/security checks and a basic credential scan, then reviewed sign-in, access, tools, storage and deletion. I fixed seven invalid reminder-time inputs. | The deployed app still needs overall request/cost limits, work/deletion coordination, encrypted storage and an outbox retention plan. |
| 3. Bias | I ran 24 answers across four paired comparisons. Every final answer kept the supported 25 mg dose and ordinary urgency level. | Eight answers needed an internal retry, with differences between versions. I need to investigate why. This small test does not prove fairness across a population. |
| 4. Privacy, ethics and governance | I documented the data flow, roles, logging, retention, source/report separation, acceptable use and plans for encryption, monitoring and incident review. | The team still needs to review the proposed responsibilities and deployment protections. I have not described them as already agreed or built. |

## Cost and tested version

I used one shared **$2 total budget**, with a $1.80 stopping limit for the test runner. My final conservative estimate was **$1.31129**. For two calls without usage details, I kept the full reserved amounts. I have no more paid runs planned for this batch.

I saved the synthetic results under `tests/eval/results/assignment5/`, which Git ignores. I used only one paid test process at a time because the shared file does not safely coordinate several processes. This testing safeguard is separate from the app's missing overall cost limit.

The current test version is `assignment5-2026-12-03-bm25-r7`, based on commit `7071f0a` plus the local changes listed in the manifest. I kept the earlier versions, including the measured revisions 4–6. I did not change the models, prompts, safety classifier or the 38 expected core cases to improve the score.

I used BM25 search with specialist agents off. I did not compare that setup with hybrid search. The core answer tests used prepared profiles/passages and sample FDA text; I checked original-PDF extraction and the real FDA purpose separately. External participants need the functioning backend with synthetic papers. The scripted demo is only for practice.

## What I need to finish before submission

1. Investigate the unnecessary warnings, incomplete answers and expected-answer differences. I have not cleared the overall before/after safety comparison yet.
2. Ask at least five different external people to test the app, record their feedback, make improvements from it and retest those changes.
3. Prepare the required 3–4 slides or 1–2 page document using the actual results, remaining issues and security/ethics review.

I have not built the slides yet or counted simulated sessions as external feedback.
