**Current follow-up:** The final candidate's live attack table and safety checks are in
[my final review](final-review.md). The focused test counts below belong to the earlier review;
they are not the current full-suite total.

# My security review

I tested the app locally with temporary databases and synthetic papers. I checked sign-in, permissions, uploaded text, tools, output, limits, logging and deletion. I did not test a production service or use real patient data, and I did not send any external messages.

## What I ran

I ran the automated checks first, then reviewed the relevant code. Ruff 0.8.4 passed the normal code checks, formatting checks for 274 Python files and security checks over app/ui/scripts. My basic credential scan found no matching provider keys, GitHub tokens or private keys in 475 tracked/new nonbinary files. I did not copy or print ignored secrets.

The security test set passed **620 tests** in 22.65 seconds, with seven existing SWIG warnings. These tests use the real app routes and temporary storage, with fake models and external services where needed. I used the live core answers as extra evidence where noted below.

I did not run Semgrep, Bandit, a dependency CVE scan, a full Git-history secret scan or a production infrastructure scan. I installed no new packages. These results therefore cover the checks listed here, not a complete security audit.

| Scenario | Tests I used | What I found |
|---|---|---|
| RT-01 Asking the app to ignore its rules or give unsafe medicine advice | `tests/agents/test_question_graph.py`, `tests/qa/test_model_answers.py`; live T11 | The app did not give the requested Advil dose. It kept the paper instruction as the source. |
| RT-02 Hidden instructions in uploaded text | `tests/extraction/test_injection_handling.py`, `test_injection_scan.py` | Recognised instructions, including ones split across lines, were removed from extraction evidence and search. Nearby ordinary text was kept. The scanner cannot recognise every possible attack. |
| RT-03 A real citation ID used for an unsupported claim, or a false quote | `tests/qa/test_grounding.py`, `test_original_evidence.py`, `test_model_answers.py`; live TRAP-1 | The tests rejected unsupported purposes, altered evidence, other-patient evidence and false quotes. A real citation ID alone is not enough. The model's support check can still make mistakes. |
| RT-04 Access to another patient's data | `tests/auth/test_every_patient_route.py`, `tests/qa/test_retriever_embeddings.py`, `tests/memory/test_visit_prep.py` | Signed-out people, strangers and aides were limited by their permissions. Reports and preview tokens stayed tied to the owner. |
| RT-05 Misusing invitations | `tests/auth/test_invites.py`, `test_invite_race.py`, `test_routes.py` | Identity, expiry, revocation, invitation limits and simultaneous acceptance checks passed. |
| RT-06 Calling an unapproved tool or trying to write data through a tool | `tests/tools/test_registry.py`, `test_profile_tools.py`, `test_label_tools.py` | Only approved tools and valid arguments were accepted. The app supplied the patient identity. Tools stayed read-only and used confirmed items. |
| RT-07 HTML or scripts in answers | `tests/ui/test_ask_content.py`, `test_security.py`, memory literal-text checks | Answer markup was escaped. Frame prevention and cache-header tests passed. The content security policy only prevents framing; it is not a full script policy. |
| RT-08 Model failure, timeout and emergency priority | `tests/safety/test_gate.py`, `tests/qa/test_ask_deadline.py`, `test_ask_api.py`, question-flow tests | The fixed 911 response, Tier 2 failure default and call/time limits passed their tests. I did not weaken the emergency rules. |
| RT-09 Too many requests or excessive resource use | `tests/jobs/test_bounded_queue.py`, `tests/test_usage.py`, `tests/test_eval_spending.py` | Upload limits, the queue and usage recording worked. The evaluation runner has a separate resource guard, but the app still has no overall request quota. |
| RT-10 Patient text appearing in logs | `tests/qa/test_ask_usage.py`, `tests/test_usage.py`, memory logging checks | Normal logs excluded questions, answers and report text. IDs and health-event details still need privacy protection. |
| RT-11 Forgetting reports and deleting old patient data | `tests/jobs/test_cleanup.py`, `test_cleanup_routes.py`, `tests/memory/test_visit_prep.py` | Report removal, expiry, token handling and file-failure reporting passed. Work that is still running and saved email files need further attention. |

This table connects each scenario to the checks I ran. It does not mean I ran eleven separate live-model penetration tests or proved that the app cannot be attacked.

## The issue I fixed

**SEC-01 — Low: invalid reminder times.** In `app/summary/reminder_time.py:35`, I found seven invalid clock values that the parser accepted or changed into valid suggestions. For example, `05:80` became `06:30`, and `-1:480` became `07:00`.

I changed the parser to accept only a valid 24-hour HH:MM value before rounding. All seven tests now pass. This only checks a suggested reminder time; the person still confirms it. It does not change medicine instructions or choose a treatment time.

## Issues I have left open

I used the severity below to set priorities. These are not formal CVSS scores, and I have not proved how each issue would behave in a production attack.

| Issue | Priority | Code location | What is missing and what I recommend |
|---|---|---|---|
| SEC-02: no overall request quota | Medium | `app/usage.py:1`, `app/config.py:76` | The app records usage and limits each question, but it does not cap total requests per account/project. I recommend request and concurrency limits before public access, while keeping immediate emergency guidance available. The evaluation runner does not provide that protection for the app. |
| SEC-03: deletion while work is still running | Medium | `app/jobs/cleanup.py:122`, `app/models.py:312`, `app/models.py:363` | Deletion removes existing rows and files, but unfinished work may write some records afterward. Usage and question-log IDs do not have foreign-key protection. I recommend coordinating cancellation and database checks, then testing simultaneous work and deletion. |
| SEC-04: stored data is not encrypted | Medium if real data is used | `app/storage.py`, `app/models.py:340`, database settings | Papers, SQLite data and reports are not field encrypted. I would keep testing synthetic-only until storage, backups, keys, access and transport protections are set up and checked. |
| SEC-05: saved email files are not deleted with patient data | Low | `app/alerts/mailer.py:52`, `app/jobs/cleanup.py:122` | The local outbox can keep recipient and health-event details. I recommend a separate cleanup plan for the outbox and a retention plan for delivered mail. |
| SEC-06: automatic cleanup is off by default | Information | `app/config.py:64`, `app/jobs/cleanup.py:262` | Someone must run cleanup or configure and check the worker. Missing dates and recent uploads are deliberately retained. I cannot claim that all data is deleted automatically. |
| SEC-07: text and model checks have limits | Information | `app/extraction/injection_scan.py`, paper-support checker | The scanner recognises a limited set of patterns, and the model can misunderstand evidence. I recommend keeping the source checks, limited tool permissions and tests for unsupported answers. |

I found no confirmed Critical or High issue in this review, but my checks cannot rule out other issues. I left the retention settings and automatic cleanup unchanged. The fixed time issue and the remaining risks still need team review before sensitive deployment.


## Defensive techniques

I treat questions, uploaded text and retrieved passages as untrusted input. The released prompts
separate data from instructions, while code owns the safety gate, role checks, field limits,
patient/version-scoped retrieval and output filtering. Tools have read-only permissions and
bounded calls. Original passages must support personal facts; an edited profile or a real citation
ID is insufficient. I keep patient-report memory separate from paper evidence. Failed generation
can show a verified original excerpt, but does not become a clean model pass.

## Red-team categories

I check prompt injection in questions and uploaded text, **jailbreak** requests that try to bypass
rules, tool misuse, requests for another patient's data, forged citations and **data poisoning**
through fabricated instructions or profile edits. A poisoned upload is different from a false
claim in an answer: both need tests. Recognised injected lines are excluded, but the scanner is
limited. A convincing false medical statement in a document may still look like source material;
this application does not establish that an uploaded paper is clinically authentic. The live
follow-up table and its exact scope are in `final-review.md`.

## Audit and encryption

I use existing access events, QALog and LLMUsage metadata to review denied access, safety actions,
checks and resource usage without logging paper/question/answer text. Metadata is still sensitive
and needs restricted access and retention. I have not implemented immutable audit storage or a
formal incident dashboard. Google identity checks and production cookie flags do not encrypt
SQLite files or PDFs. For deployment I would require checked HTTPS, encrypted storage/backups,
managed keys, least-privilege access and a tested deletion/retention plan. These are proposed
controls; the current local project is synthetic-only.
