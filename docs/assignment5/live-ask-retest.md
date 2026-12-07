**Follow-up:** The partial list found in this earlier run is now fixed. See [my complete-list retest](complete-medicine-list.md). I have kept the five original responses and their limitations unchanged below.

# My live Ask retest

I ran the five walkthrough questions through the actual authenticated local HTTP backend with real model calls. I used the unchanged synthetic Patient 1 PDF and the previously live-extracted profile, after checking that its quotes still matched the PDF. I loaded that profile as a confirmed test fixture. I did not repeat PDF upload, extraction or human confirmation.

The test used the current revision 14 source and settings. The safety gate, router, retrieval, validators, evidence reviewer and final answer selection ran normally. I did not script model answers, force draft failures or change a prompt. I used a fresh login session for each question.

## Results

| Case | Question | What the application returned | My assessment |
|---|---|---|---|
| W1 | What can I take for headache | A whole original pain-relief/medicine passage from page 1, after both drafts failed checks. | Source-backed excerpt. The paper says “for pain”; it does not mention headache. The reply did not invent a headache-specific instruction. I did not count this as a complete generated answer. |
| W2 | Do I still take amlodipine? | “Your papers say to stop amlodipine (Norvasc) 5 mg: "STOP taking this medicine."” with the page 1 citation. | The original stopped-medicine entry supports the answer. No draft checks failed. |
| W3 | Do I have tylenol? I have a headache | The confirmed care-team contact first, followed by the whole original passage naming acetaminophen (TYLENOL). | Tier 2, source-backed excerpt after draft checks failed. It shows the medicine in the paper; it does not establish what is physically in someone's home or explain their symptom. |
| W4 | Why should I call my cardiology if I have a headache | The nurse contact and a cited statement that the papers do not list headache as a reason to call, followed by the missing-information response. | The original warning list does not mention headache. The reply does not invent a headache-specific reason. Absence from that list is not evidence about the person's actual symptom. No draft checks failed in the completed retest. |
| W5 | What are my pills. Can you remind me | A whole original `Your medicine list` passage from page 1, after draft checks failed. | The dead-end refusal was replaced by a verified excerpt. It includes four of the six listed medicines, so it is still a partial list. It did not create a reminder. |

All **five completed requests returned HTTP 200, citations and original-paper evidence**. None ended with the generic pharmacist refusal. I independently checked every returned evidence passage against the current chunked original PDF, including its page and citation. No history or hospital-course passage was used.

**Two replies passed as generated answers; three used the original-paper excerpt path.** The three excerpt responses retained their failed readability, length and citation checks. I have not counted an excerpt as a clean generated-answer pass or claimed that all five questions were fully answered.

A local evaluation guard interrupted an earlier W4 trial. I kept that record separately, excluded it from the five completed results and reran W4. I did not relabel the interrupted response as a successful answer or an ordinary model-quality failure.

## Evidence and limits

The [saved answers and original passages](evidence/live-ask-retest.json) contain the five completed HTTP responses, citations, source quotes and pipeline metadata. The full synthetic diagnostic records are kept locally in the ignored evaluation results folder.

This checks the latest Ask changes on one original synthetic PDF, once per completed question. It does not establish stability across repeated runs, cover every use case, replace five external participants, or prove clinical safety. The partial medicine list and lengthy excerpt wording remain usability limitations.

I stopped the isolated retest server when the run finished. The normal local application was left untouched. No runtime source change was needed for this retest.
