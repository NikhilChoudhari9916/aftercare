# My privacy, ethics and governance review

I checked what the app stores, what it sends to outside services, who can see it and how deletion works. I am using **synthetic data only** for this course project. Some protections below are plans for future deployment; I have not claimed that they are already built or that the app is approved for clinical care.

## Where the data goes

| Data | What I checked | Current limit |
|---|---|---|
| Original PDF and extracted pages | The app stores them locally and in SQLite. Answers use the original text to support citations. | They are not field encrypted. The app supports digital-text PDFs, and I have not used real patient papers. |
| PDF extraction | The app sends extracted text to the hosted model to build a structured profile. | This can include the whole document text, not just a few search results. |
| Questions | The app sends the question, confirmed context, retrieved passages and relevant conversation context for routing, answering and checking. The safety classifier receives its safety context. | Confirming an edit does not make it a fact from the original paper. Unsupported or disputed edits cannot become medical instructions. |
| FDA lookup | The app looks up a confirmed medicine name. | It does not send the patient ID, full question or paper in that lookup. Only general purpose information is allowed, labelled separately. It cannot establish the patient's reason, dose or outside warning advice. |
| Google sign-in | The app requests openid/email/profile and stores hashes of session tokens. | It does not request Calendar or Drive access. GitHub permissions do not grant access to patient records. |
| Visit-prep reports | Symptoms, taken/missed doses and questions are stored separately for the owner and linked to the current paper version. | They remain personal reports. They do not become paper evidence or change medicine answers, doses or schedules. |
| Calendar download | The app creates an ICS file with private titles by default. | Choosing detailed titles can reveal medicine names. Downloading the file does not book an appointment or grant calendar-account access. |
| Aide alerts | The owner can opt into limited alerts. The app uses SMTP when configured, or saves email files locally. | Recipient and health-event details are sensitive. Patient-file deletion does not remove delivered mail or the local outbox. |

In this tested version, Ask does not use RxNorm or MedlinePlus as answer evidence. I have not checked the provider's account-specific retention, training or service terms through this code review. Those need review before any sensitive use. Running the interface locally does not keep all processing local: text can still go to the hosted model.

## Who can access each part

I checked the owner and aide roles separately. The owner controls their papers, confirmation, questions, reports, exports, invitations and patient-data deletion. An invited aide can read the schedule and receive only the emergency alerts the owner chooses to share. An aide cannot use Ask or see the papers, summary or visit-prep reports.

The app checks access on each request, including after access is revoked. Requests from strangers are denied without exposing patient content. Tests covered signed-out people, strangers, owners, aides, expired sessions and revoked access.

I also checked the sign-in protections: Google state/nonce/PKCE, hashed sessions, HttpOnly and SameSite=Lax cookies, Secure cookies in production, session expiry, idle expiry and browser-origin checks for writes. Development login is limited to local use and is rejected in production. These checks still need a deployment review before public use.

## What the logs contain

Normal QALog and LLMUsage records hold IDs, safety tiers, tool/check names, counts, performance and model-usage metadata. They do not hold the paper, question, answer or report text. IDs and health-event details can still be linked to a person, so I would treat them as sensitive rather than anonymous.

`LOG_PATIENT_TEXT` is off by default and is rejected in production. My saved evaluation text is synthetic and ignored by Git. I have not included real patient details, participant identities or credentials in the evidence files.

## Saving, correcting and deleting reports

A report needs a preview and a separate confirmation before it is saved. A correction needs a new review. Used preview receipts stop an old preview from restoring a deleted or replaced report; the receipts do not contain the report text.

Deleting one report or all reports leaves the papers intact. Full patient-data deletion removes the current patient records, conversation context and stored files. If file removal fails, the app reports the failure. It does not silently claim that everything was removed. This endpoint does not delete the sign-in identity or login sessions; account deletion is separate work.

## Retention and remaining privacy work

The expiry rule is 30 days after discharge, with a safeguard for recent uploads. If the date is missing or invalid, the app keeps the record rather than inventing a deletion date. **Automatic cleanup is off by default**, so someone must run cleanup or configure and check the worker. I cannot say that deletion is fully automatic.

Work that is still running may write some records after deletion. Saved email files also need a separate cleanup plan. I recorded both gaps in the security report.

Before using sensitive data, I would need encrypted storage and backups, managed keys, limited access, checked HTTPS/proxy settings, tested deletion across backups and services, and clear provider/outbox retention. These are proposed protections, not completed features. Credentials should stay in local environment settings and be rotated through the provider if exposed.

## My ethics and acceptable-use checks

- I am testing synthetic adult discharge scenarios for education. The app explains written instructions; it must not diagnose, prescribe, override a clinician or decide treatment.
- I expect missing or conflicting instructions to be explained, with a request to contact the care team. The app should not choose which instruction to follow. Emergency guidance comes first, but the app is not an emergency monitoring service.
- I expect general FDA purposes to stay clearly separate from patient-specific facts. Every medical statement about the patient needs support from the paper. A real quote or a positive model check alone does not prove the interpretation is correct.
- I do not want the app to infer race, nationality, literacy, ability or clinical needs from a name, pronoun, reader age or English familiarity. Clearer wording is useful; changing facts or urgency is not. I recorded the actual paired results and limits in `bias-evaluation.md`.
- I expect empty logs to mean no records, not perfect medicine adherence or no symptoms. A personal symptom report is not a verified diagnosis.
- I recorded voluntary feedback for five external participants using synthetic papers; two records contain feedback only, without task timings or ratings. I will use participant codes and record tasks, observations, feedback and improvements without collecting unnecessary names or health details. Separate accounts or incognito windows do not count as separate people.

## How I would handle review and problems

I would like the team to agree on who owns each release and who reviews each change, with the same checks for everyone. I would record decisions about source policy and expected answers before changing the test results. This is a proposed process; I have not claimed that the team has approved it.

For each release, I would review emergency results, unsupported answers, unnecessary warnings, fallbacks, source separation, access between patients, response time and resource usage. I would use minimal logs for monitoring and synthetic examples for debugging.

If an unsafe answer or access leak is found, I would pause the affected feature, keep only the details needed to investigate, fix the cause, add a test and check it before enabling the feature again. Clinical and privacy review would be needed before real healthcare use.

I resolved the reviewed medicine-status and expected-answer differences in the follow-up checks. I still need to address the deployment gaps, record participant retests where available and prepare the final submission. The session guide records the feedback and local improvements already received. Writing this report does not complete those remaining steps.


## Current acceptable-use policy

I keep the formal allowed uses, prohibited uses, uncertainty rules and proposed oversight in
[my acceptable-use policy](acceptable-use.md). The two fixed abbreviation definitions are
separately sourced reference information, used only for terms present in the current paper;
they do not introduce a diagnosis or patient-specific clinical fact.
