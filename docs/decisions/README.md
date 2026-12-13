# Decision log (ADRs)

Every important project decision is recorded here as an **Architecture Decision Record (ADR)**: one short, numbered file that says what we decided, why, and what it costs us. This is how we keep a history of *why* the project looks the way it does.

## Rules

1. **One decision per file**, numbered in order: `NNNN-short-title.md`. Copy [`template.md`](template.md).
2. **Accepted ADRs are never rewritten.** To change a decision, write a **new** ADR that says `Supersedes: ADR-NNNN`, and change only the old one's status line to `Superseded by ADR-MMMM`. Git keeps the full history; the files keep the reasoning.
3. **Statuses:** `Proposed` (open for discussion) → `Accepted` (the team agreed) → `Superseded by ADR-NNNN` or `Deprecated`.
4. A new or changed ADR goes through a pull request like code. Accepting one needs approval from **both** other teammates.
5. When an ADR changes how we build things, update `CLAUDE.md` in the **same** pull request, so Claude Code follows the current decision.

## Index

| ADR | Decision | Status |
|-----|----------|--------|
| [0001](0001-record-decisions.md) | Record architecture decisions as ADRs | Accepted |
| [0002](0002-scope-explain-only.md) | Scope: explain only, adults, first 30 days, synthetic data | Partly superseded by 0045 |
| [0003](0003-backend-and-ui-separation.md) | FastAPI backend; UI is a separate client over HTTP | Accepted |
| [0004](0004-two-pipelines-safety-in-code.md) | Two pipelines; fixed code decides whether safety checks run | Accepted |
| [0005](0005-three-tier-safety-gate.md) | Three-tier safety gate: rules + classifier run 3 times | Accepted |
| [0006](0006-deterministic-schedule.md) | Schedules, doses, and dates computed by code, never the LLM | Accepted |
| [0007](0007-digital-pdf-and-confirmation.md) | Digital PDFs only; patient confirms every extracted item | Accepted |
| [0008](0008-hand-written-agents.md) | Hand-written agents on the Anthropic SDK, with hard limits | Superseded by ADR-0035 |
| [0009](0009-streamlit-ui.md) | Streamlit for the MVP UI | Superseded by ADR-0010 |
| [0010](0010-nicegui-ui.md) | NiceGUI for the web UI | Accepted |
| [0011](0011-sqlite-sqlmodel.md) | SQLite + SQLModel for the MVP database | Accepted |
| [0012](0012-bm25-first-retrieval.md) | BM25 + aliases first; embeddings only if a retrieval test fails | Superseded by ADR-0028 |
| [0013](0013-local-storage-abstraction.md) | Local file storage behind `app/storage.py` | Accepted |
| [0014](0014-versioned-prompts-and-eval.md) | Prompts are versioned files, gated by the eval suite | Accepted |
| [0015](0015-team-git-workflow.md) | Protected `main`, reviewed PRs, pre-commit, and CI | Accepted |
| [0016](0016-claude-code-setup.md) | Coding principles in `CLAUDE.md`; two official plugins | Accepted |
| [0017](0017-public-repository.md) | Public GitHub repository from the start | Accepted |
| [0018](0018-model-choice.md) | Sonnet 5.5 for main work, Haiku 5.5 for fast checks, Opus when needed | Accepted |
| [0019](0019-python-312.md) | Python 3.12 for everyone and CI | Accepted |
| [0020](0020-s3-for-deployed-demo.md) | S3 storage only for the final demo; local for all development | Superseded in part by ADR-0067 (no S3; local storage still holds) |
| [0021](0021-google-sign-in-shared-login.md) | Google sign-in for identity only; patients and aides are the same kind of user | Sign-in stands; shared login superseded by ADR-0032 |
| [0022](0022-ics-first-calendar-later.md) | Downloadable `.ics` first; Google Calendar sync later | Accepted |
| [0023](0023-medlineplus-for-terms.md) | MedlinePlus as the cited source for plain-language terms | Partly superseded by 0045 |
| [0024](0024-long-term-memory-deferred.md) | Long-term memory deferred; rules set now | Superseded by ADR-0029 |
| [0025](0025-diet-and-physio-agents-later.md) | Diet and physio agents planned as later specialists | Accepted |
| [0026](0026-third-party-skills.md) | Eight third-party Claude Code skills, with guardrails | Accepted |
| [0027](0027-fda-purpose-and-warnings-only.md) | openFDA labels contribute purpose and warnings only, never dosage | Partly superseded by 0045 |
| [0028](0028-hybrid-retrieval-faiss.md) | Per-patient hybrid retrieval (BM25 + embeddings in FAISS) | Accepted |
| [0029](0029-long-term-memory-in-scope.md) | Short-term and long-term memory are in scope | Accepted |
| [0030](0030-deck-scope-and-pipeline.md) | Use cases, pipeline steps, and input scope from the Assignment 3 deck (PDF input only) | Accepted |
| [0031](0031-privacy-and-data-handling.md) | Privacy and data-handling rules from the Assignment 3 deck | Accepted |
| [0032](0032-invited-aides-limited-role.md) | Aides are invited by email and get a limited role | Accepted |
| [0033](0033-backend-owns-sign-in.md) | The backend owns Google sign-in and the session | Accepted |
| [0034](0034-in-process-job-runner.md) | Slow work runs as background jobs in an in-process runner | Accepted |
| [0035](0035-langgraph-orchestration.md) | LangGraph orchestrates the upload and question workflows | Accepted |
| [0036](0036-assignment-slice.md) | A thin end-to-end slice for the assignment, with deliberate deferrals | Accepted |
| [0037](0037-dev-only-test-login.md) | A development-only test login until a Google test client exists | Accepted |
| [0038](0038-warm-friendly-design-system.md) | A warm, friendly design system on NiceGUI, with no new libraries | Partly superseded by 0039 |
| [0039](0039-midnight-glass-theme.md) | A dark "midnight glass" theme, replacing the cream palette | Superseded in part by 0068 (the look; its accessibility rules still hold) |
| [0040](0040-summary-schedule-calendar-from-code.md) | The summary, schedule and calendar are built by plain code from the confirmed profile | Accepted |
| [0041](0041-safety-gate-design.md) | How the safety gate is built | Accepted |
| [0042](0042-patient-plan-for-times-and-visits.md) | The patient's own plan for reminder times and visits, kept apart from the papers | Accepted |
| [0043](0043-retriever-implementation.md) | How the retriever is built, and the embedding model as an optional install | Accepted |
| [0044](0044-question-workflow-slice.md) | The question workflow for the assignment slice: router, one tool-using agent, validators, session memory | Accepted |
| [0045](0045-answers-from-confirmed-papers-only.md) | Answers use only confirmed uploaded papers, with claim-support checks and context-only memory | Accepted |
| [0046](0046-original-excerpts-and-edit-history.md) | Release original excerpts, retain edit comparisons, and withhold disputed values | Accepted |
| [0047](0047-original-medicine-list-answers.md) | Fixed answers from complete original medicine rows and clarification for ambiguous references | Accepted |
| [0048](0048-fda-label-for-plain-purpose-questions.md) | The FDA label answers a plain "what is it for?" question the papers do not, as general information | Accepted (review pending) |
| [0049](0049-paused-and-not-stated-medicine-statuses.md) | Two new medicine statuses: PAUSED (held for now) and NOT_STATED (the papers give none) | Accepted (review pending) |
| [0050](0050-allergies-pending-results-and-special-notes.md) | Show allergies, pending test results and special notes as the papers state them, never checked against medicines | Accepted (review pending) |
| [0051](0051-warn-about-lines-with-a-dose-that-were-not-extracted.md) | Warn the patient about lines with a dose that no extracted item covers, and require a tick before confirming | Accepted (review pending) |
| [0052](0052-confirm-one-step-at-a-time.md) | The confirmation screen shows one step at a time, with warning signs, phone numbers, diet limits and notes checked together | Accepted (review pending) |
| [0053](0053-leave-instruction-lines-out-of-search-and-extraction.md) | Lines that talk to an AI are left out of search, the model's sources and the extracted list | Accepted (review pending) |
| [0054](0054-finished-courses-and-courses-with-no-last-day.md) | A course whose last day has passed is shown as finished, and a length with no last day is never guessed | Accepted (review pending) |
| [0055](0055-record-model-usage-per-call.md) | Record what every model call used, with no text, before setting any limit | Accepted (review pending) |
| [0056](0056-recommendations-page-read-and-understand-and-no-quote-box.md) | A Recommendations page, "I have read and understand", and no quote box on the confirmation card | Accepted (review pending) |
| [0057](0057-reminder-times-as-questions-with-a-model-that-only-reads-words.md) | Reminder times are asked as one question per part of the day; a model may read a time from the patient's own words, and code and the patient decide | Accepted (review pending) |
| [0058](0058-deadlines-and-a-bounded-upload-queue.md) | One deadline for a question's model calls, one for a drug-label lookup, and a bounded upload line | Accepted (review pending) |
| [0059](0059-ask-answers-are-written-by-the-model-again.md) | Ask's answers are written by the model again, behind the checks, with the original wording shown beneath | Accepted (review pending, live evaluation not yet run) |
| [0060](0060-aide-invites-and-emergency-alerts.md) | Aide invites by email, and emergency alerts to an aide the patient chooses | Accepted (review pending; invites built, alerts not yet) |
| [0061](0061-the-model-words-list-answers-and-code-checks-them.md) | The model words the medicine-list answers too, code checks the list is complete, and every code-written Tier 2 reply leads with the care team's name and number | Accepted (review pending, live evaluation not yet run) |
| [0062](0062-patient-data-deletion-and-expiry.md) | A patient's data is deleted on request and 30 days after discharge, and finished aide invitations are purged | Accepted (review pending) |
| [0063](0063-summary-and-schedule-agents.md) | Summary and schedule agents, each with its own prompt and tools, behind a switch that stays off until their live evaluation | Accepted: on by default since ADR-0074 |
| [0064](0064-request-ids-step-traces-and-an-ask-limit.md) | Request IDs, step traces with no patient text, and a limit on simultaneous questions | Proposed (traces being built; the Ask limit needs the team's OK) |
| [0065](0065-orchestrator-for-multi-part-questions.md) | An orchestrator splits a multi-part question into up to three parts, runs each through the same checks, and code merges them, behind a switch until its live evaluation | Accepted: on by default since ADR-0074 |
| [0066](0066-ask-keeps-answering-after-an-edit.md) | Ask keeps answering after an edit: the edited item is left out of the profile and search, and a fixed note follows the answer | Accepted (user instruction 2026-12-10; team review pending) |
| [0067](0067-host-the-demo-on-one-oracle-always-free-server.md) | Host the demo on one Oracle Cloud Always Free server behind Caddy, with local storage on its disk (replaces ADR-0020's S3 plan) | Accepted (user-directed 2026-12-11; team review pending) |
| [0068](0068-ask-first-home-and-paper-theme.md) | Ask is the home screen, with a Today rail, the cited lines beside each answer, and a light "paper" look from the approved mockup | Accepted (user-directed 2026-12-11; team review pending) |
| [0069](0069-label-purposes-in-plain-words.md) | "What is each of my medicines for?" gets each label's purpose in plain words, every phrase checked by code (label's own words if a check fails), and a turn over the tool limit runs the calls that fit | Accepted (user instruction 2026-12-11; team review pending, full live evaluation not yet run) |
| [0070](0070-semantic-reading-and-agent-written-purposes.md) | A model reads what each question asks (no phrase lists); the agent writes list and purpose answers, may cite a drug label's general use under code checks, and the code-written replies become its fallback | Accepted (user instruction 2026-12-11; team review pending, live Haiku checks only) |
| [0071](0071-label-purpose-evidence.md) | Label purposes use original wording; stop and pause statements need matching original-paper citations and evidence | Implemented locally by request; review and merge pending |
| [0072](0072-complete-original-instructions.md) | Complete medicine and visit instructions, a focused original-visit fallback, and separate weighing instructions | Implemented locally by request; review and merge pending |
| [0073](0073-diet-agent-general-guidance.md) | A diet agent under the orchestrator answers "what should I eat?" from the papers, sourced general guidance and the patient's cautions, in Ask and in Recommendations' "Dietary choices"; code only checks its answer and falls back to a code-written list | Accepted (owner's instruction 2026-12-12: on by default; clinician review pending) |
| [0074](0074-specialist-agents-and-orchestrator-on.md) | The specialist agents and the orchestrator are on by default; new work is built around them | Accepted (user-directed 2026-12-12; team review pending) |
| [0075](0075-what-the-patient-enters-is-the-truth.md) | What the patient enters is taken as the truth: an edited item is used everywhere, labelled, and blocks nothing; only a removed item, or a paper value the patient replaced, stays out of answers | Accepted (owner's instruction 2026-12-12; team review pending) |
| [0076](0076-the-patients-schedule-is-a-source.md) | The patient's own schedule (code-built from the papers and their reminder times) is a source answers may cite, tagged "From your schedule" | Accepted (owner's instruction 2026-12-12; team review pending) |
| [0077](0077-quick-setup-and-summary-in-ask.md) | Quick setup: only items that need a look get a step, one Confirm keeps the rest; the Summary is folded into the Ask home | Accepted (owner's instruction 2026-12-12; team review pending) |
| [0078](0078-first-day-gives-the-last-day.md) | A course's first day at home gives its last day: code reads the length from the papers and does first day + length − 1; the patient picks the first day | Accepted (owner's instruction 2026-12-12; team review pending) |
| [0079](0079-condition-diet-from-official-pages.md) | Diet advice for the condition the papers name, fetched from official NIH and MedlinePlus pages, cited and linked as [W#] | Accepted (owner's instruction 2026-12-12; team review pending) |
| [0080](0080-four-paper-display-and-reminder-fixes.md) | Complete medicine instructions across the four paper layouts, faithful reminders, readable visit evidence and explicit date conflicts | Implemented locally by request; review and merge pending |
| [0081](0081-recover-urgent-source-context.md) | Recover complete urgent instructions from current original evidence and preserve stopped-medicine intent across routing | Implemented locally by request; review and merge pending |
