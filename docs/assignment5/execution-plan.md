# My Assignment 5 progress

I completed the three follow-up tasks locally. The details, measured results and remaining limits are in [my follow-up review](follow-up-review.md).

| Task | What I completed | Limit I kept in the report |
|---|---|---|
| Baseline repair | I removed duplicate fields, added strict JSON reading and made the source check work across squash merges without accepting changed files. | A matching setup is not proof that tests were run; the actual result records are separate. |
| Incomplete answers and warnings | I added a current-paper excerpt response after rejected drafts, clarified unsourced medicine descriptions, repaired printed aliases/status expectations and selected classifier v4 after repeated comparisons. The two fresh PDF extractions had no comparison issues. | Exact excerpts are not clean model passes. Changed source/expected-answer data cannot be used to claim a direct accuracy gain. Some quoted answers are longer than a short model answer. |
| Bias retries | I ran 24 reordered comparisons, fixed a measured greeting-name readability penalty and retested the name pair six times. | One support-review retry remains in the name retest, and the original eight retries lack saved drafts. I have not claimed population-wide fairness. |

The final offline suite passed **2,195 tests**.

## What remains before submission

1. Collect feedback from at least five distinct external people using synthetic papers and the real backend.
2. Record the problems they find, apply improvements, and retest the affected tasks.
3. Prepare the required 3–4 slides or 1–2 page document with the measured results, limitations, security, ethics and sources.

The security/privacy reports already describe the current controls and conceptual deployment plans. Production quotas, encrypted storage, deletion coordination and outbox retention remain deployment gaps. I have not described those plans as implemented.
