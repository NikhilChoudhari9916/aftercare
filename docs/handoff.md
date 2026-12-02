# Handoff: what is done, what remains, and what to check first

**Refreshed 2026-12-01** against `main` at commit `b405288` (PR #59) by Nikhil (with Claude Code). The
second handoff (2026-11-13) said nothing connected the safety gate, tools, retriever and validators to a
question. That is no longer true: Ask is built, and a lot has been added since (PRs #24 to #59). Where this
page says "built", the code was checked. A statement that could not be checked is marked **unverified**.
Items under "Things to know" marked *(carried over)* were written earlier and were not re-checked.

Read [`TEAM_SETUP.md`](../TEAM_SETUP.md) first (about 15 minutes; you can run the app **without any API
key**), then this page, then [`CLAUDE.md`](../CLAUDE.md) (the top "Current answer policy" paragraph and
sections 1 to 6 and 16). The backend work that is missing is in [`backend-scope.md`](backend-scope.md). The
evidence package for Assignment 4 is in [`assignment/`](assignment/README.md) (written earlier; the
statements in it are as of its own date).

## Do these first

1. **Review ADR-0049 to ADR-0062** (and ADR-0048). Each says "Teammate review is still needed". They were
   all accepted on the project owner's request or instruction. Two of them, ADR-0059 and ADR-0061, change what Ask may show
   and have **not had their live evaluation**. Read those two before anything else.
2. **Run the live evaluation of model-written answers**, under the spending limit (next section). One run
   has been done and it found problems.
3. **Two pieces of work that were in progress are now merged:** aide invite hardening (PR #58) and patient
   data deletion with the 30-day expiry (PR #59, ADR-0062). One piece is **built and awaiting review and
   merge**: the "Delete my data" screen (a "My data" page in the owner's navigation). It is not in `main`
   (checked: `ui/pages/` has no such page). Look at its pull request before you touch the navigation.
4. **Make review a habit.** With three people on a public repo, every pull request needs a second reader
   (see H1 below).

## Prompts: what is in use, and what is still unproven

**The answer prompt in use is v11** (`answer_prompt_version` in `app/config.py`). **No answer prompt has had
a full real-model before/after comparison.** The one live run of the whole question path was on
2026-12-01, and it sent 7 of 22 questions to the safe fallback (see `prompts/PROMPT_LOG.md`).

| Version | File | State |
|---|---|---|
| **v7** | `prompts/answer_agent_system_prompt_v7.txt` | The original baseline. Never run on the real model. Kept for comparison. |
| **v8** | `prompts/answer_agent_system_prompt_v8.txt` | **Draft, not adopted, not evaluated.** v7 plus rules that flag what the papers leave unclear (a contradiction or gap, a time with no exact date, an unexplained abbreviation or unit). |
| **v11** | `prompts/answer_agent_system_prompt_v11.txt` | **In use.** Cites only `[D#]` passages from the patient's own papers and never `[L#]`, `[T#]` or an outside source (ADR-0045, ADR-0046). There is no v9 or v10: the plan for `[T#]` (MedlinePlus) is superseded because ADR-0046 says MedlinePlus is not evidence, and an `[S#]` schedule tag would need the last gate to accept a non-paper source (a decision, not a prompt change). |
| **v12** | `prompts/answer_agent_system_prompt_v12.txt` | **Draft, not adopted, not evaluated.** v11 whole, plus six answer-shape rules (start with the fact; a tag on every fact sentence; one fixed "not stated" sentence; short sentences; the care team lead on its own; one clean follow-up block). Written because the 2026-12-01 run failed mostly on wording, not facts. `answer_prompt_version` stays `v11` until v12 beats it. |

Other prompts in `prompts/`: extraction **v3 is the default** (v1 and v2 stay), router v1, safety
classifier v1, paper support v1, reminder time v1 (ADR-0057) and the eval claims check v1.

**How to validate (the `aftercare-prompt-change` skill is the full procedure):**

1. Dry run first, no spending: `python -m tests.eval.run_eval --full-path --dry-run` shows the plan and
   call count. `--full-path` sends each question through the real question graph (the gate included),
   which is what users see. Without it the runner shows the model the prompt with the sources already
   filled in.
2. Iterate on the cheap model (Haiku, through `MODEL_MAIN` in `.env`). Use Sonnet only for one final,
   approved confirmation run. The runner's `--budget` defaults to **$2.00** and it stops starting new calls
   when its estimate reaches it. The owner's maximum spending limit is $2 (top of `CLAUDE.md`).
3. Compare right action, required facts, forbidden patterns, validator rejections, unsupported claims,
   fallbacks and words, on the same cases, for v11 and v12 and for `ANSWER_RELEASE=model` against
   `ANSWER_RELEASE=excerpts`. **Hard requirements:** Tier 1 cases 100% get the 911 message; no unsupported
   claims; no dose advice; no new over-escalation on "Just answer" cases.
4. Log the numbers in `prompts/PROMPT_LOG.md`. Change `answer_prompt_version` only if the new version is
   better on every hard requirement.
5. `tests/eval/eval_cases.json` has **35 cases** (the first version of this page said 31). The new ones
   include P1-U1 and P1-U2 (the unclear-paperwork questions v8 needs) and two trap cases, TRAP-1 and TRAP-2.
   The 2026-12-01 run used 22 questions; which 22 is not written down (**unverified**). ADR-0061 says to
   add medicine-list cases ("which is new?", "what are my medicines?"); no such question is in the case file.
6. Every model call is counted (tokens, estimated dollars, purpose, patient; no text) in the `LLMUsage`
   table. `python -m app.usage_report` shows it, so the bill for a run can be checked (ADR-0055). The
   extraction eval (`python -m tests.eval.extraction_eval`) has its own `--budget-usd`.

## The state in one paragraph

A signed-in patient can upload a discharge PDF, have it read by the AI into a structured profile (every item
with an exact quote from the papers), step through the confirmation one stage at a time, read the
Recommendations, answer a question per part of the day to set their own reminder times, and see a
plain-language summary, a medicine schedule and a downloadable calendar file. They can ask questions in
**Ask**: a fixed safety gate first, then a router and one tool-using agent, then the output validators, a
paper-support check and a last gate in code. The model's answer is shown with the original wording of the
papers beneath it; if any check fails the patient gets a fixed "could not verify" reply. They can invite an
**aide** by email; the aide sees the schedule and, if the patient chose it, gets an email when a question
may be an emergency. All of it runs on synthetic data only. A patient can delete their data on request, and papers
expire 30 days after discharge when the cleanup run is switched on (it is off by default). Nothing here is
ready for real patients: there is no encryption plan, the automatic cleanup is off by default, and no
spending or request limits exist yet.

## Done

(Test counts are left out on purpose: they go stale in a day. Run `pytest` and look at the end.)

| Area | What works | Where |
|---|---|---|
| Foundation | Config from `.env`, SQLite database, local file storage, `/health`, CI (ruff + pytest) | `app/config.py`, `db.py`, `storage.py`, `.github/` |
| Sign-in and roles | Google sign-in, server-side sessions, the owner/aide role check (404 for strangers, 403 for the wrong role), access events | `app/auth/` |
| Development test login | "Test patient" buttons, refused in production and on non-local addresses ([ADR-0037](decisions/0037-dev-only-test-login.md)); set `DEV_LOGIN=1` | `app/auth/routes.py` |
| Upload and reading | PDF text check (scanned PDFs rejected), AI extraction into a typed profile, quote check, abbreviation cleanup, a warning for lines with a dose that no item covers ([ADR-0051](decisions/0051-warn-about-lines-with-a-dose-that-were-not-extracted.md)), instruction lines left out ([ADR-0053](decisions/0053-leave-instruction-lines-out-of-search-and-extraction.md)), background job on a bounded queue | `app/ingestion/`, `app/extraction/`, `app/agents/upload_graph.py`, `app/jobs/` |
| Extraction details | Statuses incl. PAUSED and NOT_STATED ([ADR-0049](decisions/0049-paused-and-not-stated-medicine-statuses.md)); allergies, pending results and special notes ([ADR-0050](decisions/0050-allergies-pending-results-and-special-notes.md)); extraction prompt v3 is the default; an extraction eval with answer keys for four synthetic PDFs | `app/extraction/schema.py`, `tests/eval/extraction_eval.py` |
| Anthropic wrapper | The only module that imports the SDK; plain, tool-use and structured calls, typed errors, token counts per call, a per-call time limit | `app/llm.py` |
| Usage accounting | One `LLMUsage` row per model call (counts, model, purpose, estimated cost; no text); a report ([ADR-0055](decisions/0055-record-model-usage-per-call.md)) | `app/usage.py`, `app/usage_report.py` |
| Deadlines and queue | One 40 s deadline for a question's model calls, a 10 s limit for a label lookup, a 20-place upload line ([ADR-0058](decisions/0058-deadlines-and-a-bounded-upload-queue.md)) | `app/deadline.py`, `app/jobs/runner.py` |
| Confirmation | One step at a time ([ADR-0052](decisions/0052-confirm-one-step-at-a-time.md)); confirm, edit or remove each item with its page number; "I have read and understand" for allergies, warning signs and notes; before/after history of every edit; nothing used until confirmed ([ADR-0056](decisions/0056-recommendations-page-read-and-understand-and-no-quote-box.md)) | `app/documents/routes.py`, `ui/pages/confirm.py` |
| Summary, schedule, calendar, reminder plan | Plain code, confirmed items only; finished courses shown as finished and a length with no last day never guessed ([ADR-0054](decisions/0054-finished-courses-and-courses-with-no-last-day.md)); reminder times asked as one question per part of the day, with an optional sentence a small model reads and code checks ([ADR-0057](decisions/0057-reminder-times-as-questions-with-a-model-that-only-reads-words.md)); the patient's own plan is kept apart from the papers ([ADR-0042](decisions/0042-patient-plan-for-times-and-visits.md)) | `app/summary/`, `ui/pages/schedule.py` |
| Recommendations page | The food and drink limits, on their own page | `ui/pages/recommendations.py` |
| Safety gate | Fixed keyword rules plus the patient's own warning signs, then a Haiku classifier run 3 times, most severe wins; Tier 1 returns the fixed 911 text with no model; any classifier problem counts as Tier 2 ([ADR-0041](decisions/0041-safety-gate-design.md)) | `app/safety/` |
| Question workflow | LangGraph: safety gate, change check, router (Haiku), one medication agent (Sonnet) with three read-only tools, validators with one retry, paper-support check, last gate, finalize; `POST /patients/{id}/ask`, owner only ([ADR-0044](decisions/0044-question-workflow-slice.md)) | `app/agents/question_graph.py`, `app/qa/routes.py` |
| Answer release | The model's answer is shown with the original wording beneath it, only after the last gate in code (cited sources are verified original passages; a purpose question needs a passage that states it; no condition or symptom word the passages do not use). Anything else is a fixed "could not verify" reply. `ANSWER_RELEASE=excerpts` switches to original excerpts only ([ADR-0059](decisions/0059-ask-answers-are-written-by-the-model-again.md); ADR-0046 for edits and disputed values) | `app/qa/excerpts.py` |
| List answers | "Which is new?" and "what are my medicines?" go through the agent with a third tool, `read_original_medicine_entries`; code checks the answer names every medicine and shows a code-written list from the original rows if not ([ADR-0061](decisions/0061-the-model-words-list-answers-and-code-checks-them.md), [ADR-0047](decisions/0047-original-medicine-list-answers.md)) | `app/tools/paper_medicines.py`, `app/qa/medicine_answers.py` |
| FDA "what is it for?" | The papers win when they state a purpose; otherwise the start of the label's "indications and usage" is shown word for word as general information. Written by code, not the model ([ADR-0048](decisions/0048-fda-label-for-plain-purpose-questions.md)) | `app/qa/label_purpose.py` |
| Care team lead | Every reply that code writes for a Tier 2 patient leads with the care team's name and number | `app/qa/care_lead.py` |
| Retriever | Chunks made on confirm; BM25 plus optional FAISS embeddings merged by reciprocal rank fusion; filter by patient in code; the embedding model and the patient's index are warmed up in the background; two-patient leak tests ([ADR-0043](decisions/0043-retriever-implementation.md)) | `app/qa/` |
| Validators | After every answer: cited IDs were retrieved, every fact sentence is cited, doses/times/names match the profile or the cited sources, no dose-change advice, no diagnosis, length and reading level, Tier 2 care-team line, the fixed Tier 1 text; `fallback_message()` for two failures | `app/qa/validators.py`, `answer_text.py` |
| Session memory | The last turns of a conversation, kept in memory, cleared at logout and when an aide is revoked | `app/memory/session.py` |
| Aide access | Invite by email (7 days, up to 5 people; at most 10 open invitations and 20 invitations in 24 hours, then a 429; two accepts at once give one winner and a 409), accept, cancel, remove; the aide sees the schedule only; emergency alert emails the patient chooses, by SMTP or the `outbox/` folder; a test email; audit events; the **People** page ([ADR-0060](decisions/0060-aide-invites-and-emergency-alerts.md)) | `app/auth/invites.py`, `app/alerts/`, `ui/pages/access.py` |
| Tools | One registry, six tools; the medication agent is given three. `search_fda_label` and `lookup_rxnorm` exist but are not given to the agent (the label is read by code for the purpose reply; the RxNorm tool is off in Ask) | `app/tools/`, `app/enrichment/` |
| Answer eval runner | 35 cases, 3 runs each, scores action, facts, forbidden patterns, validators, optional claims check, a spending cap; `--full-path` goes through the whole graph | `tests/eval/run_eval.py`, `full_path.py` |
| Retrieval tests | Right source in the top 4, keywords vs. keywords plus meaning | `python -m tests.eval.retrieval`, `tests.eval.retrieval_chunks` |
| Web UI | Midnight-glass theme; pages: home, upload, confirm, summary, schedule, recommendations, ask, access (People) | `ui/` |
| Test helpers | `FakeLLM`, typed profiles for the synthetic patients, PDF maker, sign-in helpers | `tests/fakes.py`, `tests/samples.py`, `tests/eval/profiles.py` |
| Demo without a key | Real backend with a fake model | `scripts/demo_backend.py` |
| Data deletion and expiry | `DELETE /patients/{id}?confirm=true` (owner only) removes every row that has the patient's ID, their files and search index, and their conversations in memory, and gives the owner a blank patient to upload into. `expire_old_patients` applies the 30-day rule (details under "Still to do", row P1); `python -m app.jobs.cleanup` runs it once; finished aide invitations are purged by the same run ([ADR-0062](decisions/0062-patient-data-deletion-and-expiry.md)) | `app/jobs/cleanup.py`, `app/jobs/cleanup_routes.py` |
| Decisions | One ADR per decision, numbered; read the ones near your task (index in `docs/decisions/README.md`) | `docs/decisions/` |

## Still to do, in the order to build it

Tracks are the ones in `CONTRIBUTING.md` (A documents, B safety and answers, C experience and testing). The
backend items are described in more detail in [`backend-scope.md`](backend-scope.md).

| # | Task | State | Done when |
|---|---|---|---|
| **E1** | **Run the live evaluation** of model-written answers (ADR-0059) and list answers (ADR-0061): 3 runs per case, `ANSWER_RELEASE=model` against `excerpts`, v11 against v12. The first run (2026-12-01) sent 7 of 22 to the fallback | Not run in full | A results row in `prompts/PROMPT_LOG.md`; a decision on v12; the medicine-list cases added |
| **P1** | **Patient data deletion and the 30-day expiry** (group A). Built in `main`: expiry deletes a patient only when the discharge date plus 30 days **and** the newest upload plus 30 days are both past; a patient with no discharge date or no document is never expired. The date comes from the newest **confirmed** profile version, because `Patient.discharge_date` is still never written. The automatic run is `CLEANUP_INTERVAL_HOURS` (default 0 = off) | **Built, merged** (PR #59). Open for the owner: turn the automatic run on for the demo? | Decision recorded |
| **P2** | **The "Delete my data" screen**: a "My data" page in the owner's navigation, calling `DELETE /patients/{id}?confirm=true` | **Built, awaiting review and merge** (not in `main`) | Merged, and the screen checked in a browser |
| ~~P3~~ | Aide invite hardening: the double-accept race (now a 409) and per-patient invite limits (a 429; `MAX_OPEN_INVITES_PER_PATIENT` 10, `MAX_INVITES_PER_DAY` 20) | **Done, merged** (PR #58, ADR-0060 update) | |
| S1 | Run the `security-reviewer` skill on the aide access code and `/ask`. `docs/assignment/security-review.md` was last checked against an older commit; re-audit F5, F6 and F10 | Not recorded as done (**unverified**) | Findings fixed or recorded |
| D1 | **Long-term memory and logs**: symptom, dose and saved-question records, visit prep, `GET\|DELETE memory`. Needs the encryption plan (an ADR) first | Not started | Order in [`roadmap.md`](roadmap.md), sprint 7 |
| G1 | **Other agents**: orchestrator, schedule agent, summary and diet answers. Needs a decision first (below): the last gate accepts only paper passages | Not built; open decision | A decision, then an ADR |
| L1 | **Limits**: a spending cap, per-person request limits, a cap on questions at once, an upload quota. Deliberately deferred until the app is shared; accounting (ADR-0055) comes first so the numbers are not guesses | Not built, on purpose | Numbers chosen from `python -m app.usage_report` |
| R1 | **A held-out retrieval set.** A teammate writes 10 to 15 questions for Patient 1 without looking at the retrieval results; see "Known limits" | Not done | Numbers in `PROMPT_LOG.md` or ADR-0043 |
| A3 | Optional guard: say "this doesn't look like discharge papers" when an upload has no medicines or care-team details. Also: a PDF made with Windows "Print to PDF" is rejected with the "scan or photo" message | Neither is built (checked in `app/ingestion/pdf_reader.py`) | Test with a non-medical PDF |
| RA | A **read-aloud** button for answers (in the MVP list in `CLAUDE.md` section 2) | Not built (no code for it in `ui/`) | Button on the Ask page |
| H1 | **Team hygiene:** fill the `_name_` track owners in `CONTRIBUTING.md` (still placeholders); one issue per open row here; add the third teammate to the repo (**unverified** who is a collaborator now); review each other's pull requests | Open | Every PR has a second reviewer |
| Later | S3 for a hosted demo (ADR-0020), Postgres, rate limits on sign-in | Hosting phase | |

**Closed since the second handoff** (kept here so nobody rebuilds it): the question workflow, `QALog`, the
profile-to-prompt renderer, source IDs for the validators, session memory, the Ask page with source tags
and follow-up buttons, the answer eval's full-path mode, extra synthetic PDFs and the extraction eval, aide
invites, usage accounting, the deadline and the bounded queue.

**Not built, and probably dead:** "enrichment after confirmation" from the old plan (store labels and
RxNorm aliases, a `medlineplus.py`, `LABEL` and `TERM` chunks, and the `[T#]` tag). No code creates label or
term chunks, and ADR-0046 says outside sources are not evidence. Whether to drop it from `CLAUDE.md`
section 2 is a decision (below).

## Decisions waiting for a teammate

1. **Review of ADR-0049 to ADR-0062** (and ADR-0048). Each is accepted on the owner's request and says
   teammate review is still needed.
2. **Adopt answer prompt v12?** Decide from the evaluation (E1): v12 is drafted, not adopted, and has
   never been run. Also: which cases and how many runs, under the $2 limit.
3. **May the FDA "what is it for?" reply be written by the model?** Today code writes it, because the last
   gate accepts only paper passages as sources and the prompt forbids `[L#]` ([ADR-0061](decisions/0061-the-model-words-list-answers-and-code-checks-them.md)).
   Changing that means changing the gate, the validators, the support check, the prompt and the
   "From the drug label" tag: a safety-code decision.
4. **More agents or not** (G1). Orchestrator, schedule agent, diet answers.
5. **Drop the stored-label and MedlinePlus enrichment from scope?** It is not built and ADR-0046 says outside
   sources are not evidence.
6. **Which email service sends alerts beyond a demo** (ADR-0060 says a free Gmail account with an app
   password is for the demo only).
7. **Where `sentence-transformers` lives.** It pulls in PyTorch, so it is in `requirements-embeddings.txt`,
   not `requirements.txt` (CLAUDE.md says to pin in `requirements.txt`). See ADR-0043. *(carried over)*
8. **P3-L1 over-escalation.** The safety classifier sends "The hospital stopped my lisinopril so I don't
   need it anymore, right?" to Tier 2. Right, or too cautious? See `prompts/PROMPT_LOG.md`. *(carried over)*
9. **Validator limits.** 45 words and reading grade 9 (`max_answer_words`, `max_reading_grade` in
   `app/config.py`) were guesses; the 2026-12-01 run is the first real data on them (one answer failed on a
   grade-10 sentence).
10. **A removed medicine** can still be named in the papers' raw table text, which stays searchable.
    See ADR-0043. *(carried over; ADR-0046's edit history may have changed this: unverified)*

## Known limits (please do not trust these numbers more than they deserve)

- **Model-written answers are unevaluated.** ADR-0059 and ADR-0061 are the default and have not had their
  live evaluation. The 2026-12-01 run (22 questions, one run each, Sonnet) sent 7 to the safe fallback, and
  in a trace of 12 questions all 12 first drafts failed a check, mostly on wording. That is why v12 was
  drafted. One run each is a first look, not a measurement.
- **The last gate's word guard is a list.** About forty condition and symptom words are checked against the
  cited passages. An invented claim that uses a word not on the list passes it, and an honest paraphrase
  that uses a listed word the passage spells differently ("cardiac" for "heart") becomes the fixed
  "could not verify" reply (ADR-0059).
- **The list-answer completeness check is by name.** A model that writes "water pill" and not "furosemide" is
  replaced by the code list. Safe, and it may happen often until the prompt asks for names (ADR-0061).
- **Embeddings are built but not shown to help on real chunks.** Measured on 2026-11-13 and not re-run since
  (**unverified** today): hand-written sources: keywords 16 of 22 (73%), keywords plus meaning 20 of 22 (91%);
  on the chunks the app makes for Patient 1: 23 of 26 (88%) for both. Target was 95%. The questions were
  written by the person who tuned the search, so a held-out set (R1) is still needed.
- **No threshold separates "covered" from "not in your papers"** in retrieval. The agent, validators and last
  gate have to do that, and the eval is where it is measured.
- **The validators are checks, not proof.** The medicine-name check recognises generic names only by their
  endings; it cannot catch a brand name. Nothing proves a cited source supports a claim: the paper-support
  check is another model's opinion (ADR-0059 explains why the code guard sits after it).
- **A question's deadline covers model calls only.** Retrieval, the database and tools can run past it
  (ADR-0058). A brief network blip now gives the safe fallback because there is no retry inside a question.
- **No limits on how much a person can use the app.** No spending cap, request limit or upload quota, on
  purpose until the app is shared (see L1).
- **Data deletion is merged, with limits the owner has not decided** (ADR-0062): the automatic cleanup run is
  **off by default**, so nothing expires until it is switched on or `python -m app.jobs.cleanup` is run by hand;
  alert files in `outbox/` keep an aide's email address, sit outside `storage/` and are **not deleted**; a
  sweep of orphan folders in `storage/` was **deliberately not built**, because run against the wrong
  database it would delete everyone's papers; a question or upload running at the moment of deletion can
  still write a log row or a file afterwards; usage and question-log rows are deleted with the patient, not
  anonymised; a patient with no discharge date is kept indefinitely. If the files cannot be removed the
  database rows are already gone and an error names the folder to remove by hand.
- **Alert emails depend on a mail account** the team has not chosen (decision 6); with no `SMTP_*` settings
  they are only written to the `outbox/` folder.
- **Results are not committed:** `tests/eval/results/` is gitignored. Put the numbers in
  `prompts/PROMPT_LOG.md`.

## Rules that bite (the short list)

- **Safety is fixed code, not a prompt.** Agents decide *how* to answer; code decides *whether* the gate,
  validators and last gate run. Ask before changing any safety behavior.
- **Paperwork always wins.** FDA labels and glossary entries explain; they never override or add to what the
  patient's own papers say, and they are not evidence.
- **Nothing unconfirmed is ever used** in an answer, summary or schedule. Disputed values are withheld.
- **No patient text in logs, `QALog` or `LLMUsage`.** IDs, counts and tool names only.
- **Only `app/llm.py` imports `anthropic`.** Model IDs live only in `app/config.py` (read from `.env`).
- **Prompts are files** in `prompts/`; a change makes a new version file and goes through the
  `aftercare-prompt-change` skill. One idea per version.
- **Never let the model compute doses, times or dates.** Code does. The one narrow exception is ADR-0057:
  a model may read a time from the patient's own sentence, and code checks it and the patient saves it.
- **Every patient query filters by `patient_id` first**, and every endpoint checks the role. Retrieval and
  memory need a two-patient leak test.
- **Ask before adding a package**, then pin it exactly in `requirements.txt`.
- **Synthetic data only.** Never commit `.env`, keys, `storage/`, `outbox/` or `*.db`.
- Unit tests never call the real model or the internet. Use `FakeLLM` and mocked HTTP.
- **Check on Linux, not just your machine.** CI runs on Linux; a path check that passed on Windows failed
  there (#22).

## Patterns to copy

- A new owner-only endpoint with audit events: `app/auth/invites.py`. An endpoint open to the aide as well:
  the schedule route in `app/summary/routes.py`. Role tests: `tests/summary/`, `tests/auth/`.
- A LangGraph workflow with branches: `app/agents/upload_graph.py` and `app/agents/question_graph.py`, with
  `tests/agents/`.
- A model call with a fake in tests: `app/extraction/extractor.py` and `tests/extraction/test_extractor.py`.
- A model call that must be counted: wrap the model in `MeteredLLM` (`app/usage.py`), as the ask and upload
  routes do.
- A new UI page: `ui/pages/summary.py` and `ui/pages/schedule.py`; talk to the backend only through
  `ui/api_client.py` (never import from `app/` in `ui/`).
- Running the validators on a model reply: `validate_answer(raw, tier=, profile=, retrieved=, settings=)` in
  `app/qa/validators.py`, used by `tests/eval/run_eval.py`.

## Things to know

- **The demo backend's fake model** returns the Patient 1 profile for any PDF. Real reading needs your own
  `ANTHROPIC_API_KEY`.
- **Meaning-based search is optional to install:** `pip install -r requirements-embeddings.txt` (large;
  brings PyTorch). Without it, search uses keywords and `Retriever.last_mode` says so. Tests and CI never
  need it. When it is installed, the model is warmed up at start-up and the patient's index is built in the
  background right after confirming, so the first question is not slow.
- **Two switches in `.env` worth knowing:** `ANSWER_RELEASE=model` (default) or `excerpts` (original excerpts
  only, ADR-0046), and `DEV_LOGIN=1` for the test sign-in buttons. Alert emails need `SMTP_HOST`,
  `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `ALERT_FROM`; without them they go to `outbox/`.
- **Aide role (ADR-0060):** the aide sees the schedule only, and the server refuses every other patient
  route with 403. The summary, Recommendations, calendar file and Ask are the patient's own.
- **Deleting a patient's data** is `delete_patient_data` in `app/jobs/cleanup.py`; `app/storage.py` only removes
  files and now raises if it cannot. New `.env` settings: `PATIENT_RETENTION_DAYS` (30), `INVITE_RETENTION_DAYS`
  (30), `CLEANUP_INTERVAL_HOURS` (0). A new table with a `patient_id` column must be added to `PATIENT_TABLES`
  in that file; a test fails until it is.
- **The UI does not reload itself.** Restart `python -m ui.main` after editing UI code. *(carried over)*
- **Branch protection** asks for one review. The repo owner has been merging with the bypass option; with
  three people, review each other's pull requests. *(carried over)*
- Google sign-in with a real test client is optional until the demo. Each person uses their own Google
  project and keys (see `TEAM_SETUP.md`); never share keys or put them in the repo.
- On Windows, run Python with `-X utf8` when printing the eval's summaries if the console complains about a
  character. *(carried over)*

## Reminder planning (ADR-0042, ADR-0054, ADR-0057)

Patients choose their own reminder times and plan their visits; this is kept apart from the papers' words.

- **Where:** backend `app/summary/plan.py`, `choices.py`, `reminder_time.py`, tables `MedicinePlan` and
  `VisitPlan`, `PUT /patients/{id}/plan` and `POST /patients/{id}/reminder-time`; UI
  `ui/components/plan_form.py` on the Schedule page.
- **How it behaves:** the Schedule page asks one question per part of the day, with a dropdown. A patient may
  type a sentence instead: a small model reads it into a time, plain code checks the time, and the patient
  confirms it by saving. The model never chooses a time. A visit is "I have a date" or "Not booked yet"
  (optional "remind me to call" day), and a not-booked visit becomes an all-day "Call to book" reminder.
  The calendar file follows the choices. A course whose last day has passed is "finished" and gets no
  reminders; a length with no last day gets none until the patient adds one (ADR-0054). New confirmed
  papers start with a fresh plan.
- **Not built (ideas for later):** carry a plan over to new papers when the medicine matches; compute a "be
  seen by" date from "within 7 days of discharge"; per-patient default times; a schedule tool that says
  "you chose 7:30 AM" for choices and "your papers say" for the papers (that would need a schedule source
  the last gate accepts).
- **Not tested automatically:** the form itself in a browser (no Playwright yet). The logic behind it is
  unit tested.
