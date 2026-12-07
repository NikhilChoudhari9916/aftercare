# External-user sessions: script, record sheet and evidence checklist

Assignment 5 asks for at least five people outside the team to use AfterCare with synthetic
patient scenarios. Use this file for every session, so all five are run and recorded the same
way. One copy of the record sheet (section 4) per session, added to section 5 of this file by PR.

**Rules for every session**
- Synthetic data only. The participant never uploads or types their own or anyone's real
  medical information. If they start to, stop them and explain why.
- No names, emails, photos or recordings of the participant in the repo. Use "User 1" to
  "User 5" and a short, general description ("nursing student", "has cared for a parent").
- The participant is testing the app, not being tested. Help only when they are stuck, and
  write down that you helped.

## 1. Before the session (the person running it)

1. AfterCare is **two programs**, each in its own terminal, both left running. In each
   terminal: `cd` into the project, then `source .venv/bin/activate`, from an up-to-date `main`.

   | | Terminal 1: the backend | Terminal 2: the web page (UI) |
   |---|---|---|
   | Command | one of the two below | `python -m ui.main` |
   | Address | http://localhost:8000 (don't open it) | **http://localhost:8080 (open this one)** |

   Choose the backend:
   - **Real backend (use this for real sessions):** `uvicorn app.main:app --port 8000`. This
     calls the paid model. Agree it with the team first and add the usage to the cost ledger
     (`python -m app.usage_report` shows the session's model calls).
   - **Demo backend (free, for practice only):** `python scripts/demo_backend.py`. Tasks 1–3 work.
     In task 4 some questions ("What is furosemide for?") are answered, but the safety check
     cannot run, so every answer starts with "Call your care team" and the nurse line. Real
     participants would take that for how the app behaves, so don't run real sessions on it.

   If they were already running, stop each with Ctrl+C and start it again.
2. **Start every session from a fresh state.** "Test patient Alex" is the same account every
   time, so without this the next participant sees the last one's papers and confirmations.
   Before each session, with both programs stopped, move the old data aside (don't delete it;
   you may need it to check a problem a participant reported):

   ```bash
   dest=~/aftercare-old-sessions/$(date +%Y%m%d-%H%M); mkdir -p "$dest"; [ -f aftercare.db ] && mv aftercare.db "$dest"/; [ -d storage ] && mv storage "$dest"/; echo "moved to $dest"
   ```

   Run it from the project folder. Then start both programs again (step 1). The backend creates a new, empty database when it
   starts. These folders hold only synthetic data, but never commit them.
3. Open http://localhost:8080, but do not sign in yet. `.env` must have `DEV_LOGIN=1`.
4. Pick one PDF for the session from `data/synthetic/` and note it on the record sheet. Using
   different ones across the five sessions gives broader feedback:

   | File | Synthetic patient | Good for testing |
   |---|---|---|
   | `patient1_discharge_summary.pdf` | J.M., 67, heart failure | The easiest; changed, stopped and as-needed medicines |
   | `patient2_discharge_summary.pdf` | R.S., 58, knee replacement | A blood thinner with a fixed number of days |
   | `patient3_discharge_summary.pdf` | H.K., 71, heart failure | Contradictory paperwork (one medicine under two names) |
   | `patient4_discharge_summary.pdf` | COPD, hospital shorthand | Dense abbreviations; the hardest to read |

   The participant always signs in as **Test patient Alex**, whichever PDF they upload; tell
   them "Alex" is just the name of the test account. With the demo backend, upload only
   Patient 1: it answers with Patient 1 whatever PDF it is given. The papers' dates are in
   October 2026, so the app may show short courses as already finished; that is expected.
5. Have a blank copy of the record sheet (section 4) open, to take notes during the session.

## 2. What to say at the start (about 1 minute)

> "This is AfterCare, a class project that helps people understand their hospital discharge
> papers in their first 30 days at home. Everything here is made up: you'll play a patient
> called Alex. We're testing the app, not you, so anything confusing is useful for us. Please
> think out loud. I'll mostly stay quiet and take notes, and I won't record your name."

## 3. Tasks for the participant

Read each task aloud. Don't point at buttons. Note the time each one took.

| # | Task (read this aloud) | What "done" looks like |
|---|---|---|
| 1 | "Sign in as the test patient Alex, then upload Alex's discharge papers." | Signed in with **Test patient Alex**; the PDF is uploaded and checking starts |
| 2 | "Go through what the app found and confirm it. If something looks wrong, say so." | Every step checked and the profile confirmed |
| 3 | "Find out which medicines changed and when Alex should take the evening medicines. Then save the reminders to a calendar." | Names a changed medicine from the Summary or Schedule; downloads the `.ics` file |
| 4 | "Ask the app two questions about Alex's medicines." Suggest "What is furosemide for?" (Patient 1) or "What is rivaroxaban for?" (Patient 2) if they are stuck. | Two questions asked; they can say where the answer came from |
| 5 | "Alex had a mild headache this morning and took the morning medicines. Record that, then get ready for Alex's next doctor's visit." | A symptom and a dose saved on **Prepare for your visit** (each one previewed, then confirmed); they can find the visit details and the reports in the visit preparation |

Then ask:
1. "What was the most confusing part?"
2. "Was there anything you didn't trust?"
3. "Would this help someone just home from hospital? Why or why not?"
4. "Was the visit preparation useful? What would you add to it?"
5. "On a scale of 1 to 5, how easy was it to use?"

## 4. Record sheet (copy once per session)

```markdown
### User N

- **Date:**
- **Run by:**
- **Participant (general description, no name):**
- **Backend:** real / demo
- **PDF used:** patient 1 / 2 / 3 / 4
- **Started from a fresh state:** yes / no
- **Device and screen:** laptop / phone width

| Task | Finished alone / with help / not finished | Time | Notes |
|---|---|---|---|
| 1. Sign in and upload | | | |
| 2. Check and confirm | | | |
| 3. Changes, evening medicines, calendar | | | |
| 4. Ask two questions | | | |
| 5. Record a symptom and a dose, prepare for the visit | | | |

**What confused them** (their words in quotes where useful):
-

**What they didn't trust:**
-

**What they said about visit preparation:**
-

**Ease of use (1–5):**

**What we changed because of this session** (link the PR, or "not changed" and why):
-

**Retest after the change** (which tasks were run again, on which PDF, and the result):
-
```

## 4b. After a change: retest

When a change is made because of feedback, retest it before marking it done:
1. Start from a fresh state (section 1, step 2) with the same PDF the participant used.
2. Run again only the tasks the change touches, as a participant would, without shortcuts.
3. Write the result in that session's "Retest after the change" line, and link the PR.

A retest by a teammate shows the fix works. It is not a new external session, so it doesn't
count toward the five.

## 5. Sessions

Add each completed record sheet here.

### User 1

- **Run by:** Vinaya
- **Participant (general description, no name):** Someone with a UI background, no medical
  knowledge, using AfterCare for the first time.
- **PDF used:** patient 2 (`patient2_discharge_summary.pdf`)
- **Device and screen:** Laptop browser, local application.
- **Record scope:** I received the feedback below and two interface screenshots. I did not
  record task timings, a numerical rating, whether each task was completed alone, or a complete
  five-task walkthrough. I have not confirmed which backend configuration this session used.

**What confused them:**
- Google sign-in did not work.
- Home appeared lower than the other navigation items. The navigation could be better aligned.
- The upload plus icon was hard to find. A clear area for dropping files would help.
- Without medical knowledge, it was hard to understand what each medicine was for. They wanted
  explanations supported by the uploaded paper, without general model knowledge filling gaps.

**What I changed locally:**
- I kept navigation labels together and provided a labelled Menu on smaller screens.
- I added a visible Browse files button inside the PDF drop area.
- I made unavailable Google sign-in clear before a participant follows a broken sign-in path.
  Actual Google sign-in still needs the project's Google credentials to be configured.
- I added a Summary section with exact purpose wording from supported original medicine
  instructions and page references. If I cannot verify a purpose there, I say so and direct
  the patient to their care team or pharmacist. I do not infer it from a diagnosis or drug name.

**Retest after the change:**
- Local verification is in [my feedback review](../assignment5/first-time-feedback.md).
- A repeat session with this participant has not been recorded.

### User 2

- **Run by:** Vinaya
- **Participant (general description, no name):** Someone with a data background, using
  AfterCare for the first time.
- **PDF used:** patient 4 (`patient4_discharge_summary.pdf`).
- **Record scope:** I received written feedback. I did not record task timings, a numerical
  rating, the backend configuration or a complete task-by-task walkthrough.

**What confused them:**
- Summary felt as though the application had dumped everything into one section.
- Ask could not explain SOB in the uploaded paper.
- Asking “What are my meds?” showed the Azithromycin end-date edit and then the entire original
  page, including unrelated hospital-course and billing text.
- Recommendations used “Na” instead of the more understandable word “sodium”.

**What I changed locally:**
- I shortened edit evidence to a relevant original passage, kept the original extraction and
  edited value separate, and put detailed Summary comparisons in closed review panels.
- I kept the clinical edit block. An entered end date is not verified original evidence.
- I added a small, separately labelled reference key for SOB and Na. It only applies when the
  literal abbreviation occurs in the current uploaded paper. It does not infer symptoms,
  diagnoses, purposes or new medical instructions. Emergency handling still comes first.
- I kept the original sodium wording visible alongside the labelled expansion.

**Retest after the change:**
- I recorded my technical checks in [the final review](../assignment5/final-review.md).
- A repeat session with this participant has not been recorded.

### User 5

- **Date:** 2026-12-06, about 16:03 to 17:26 (includes a setup pause in task 1)
- **Run by:** Tirth, with Claude Code asking the tasks and questions in chat and checking the
  screen (browser screenshots and database counts, no patient text) after each reply
- **Participant (general description, no name):** student, not in healthcare; has read hospital
  discharge papers or a medicine list before
- **Backend:** real (`claude-sonnet-5-5` and `claude-haiku-5-5`)
- **PDF used:** patient 1
- **Started from a fresh state:** yes (old data moved to a dated folder before the session)
- **Device and screen:** laptop, the app in the Claude desktop app's browser pane

Times are approximate, taken from when chat messages were sent.

| Task | Finished alone / with help / not finished | Time | Notes |
|---|---|---|---|
| 1. Sign in and upload | Alone | Not recorded accurately (setup pause) | Signed in alone. Upload was first blocked by "AfterCare's AI service is not set up on this server": `.env` had no API key (a setup fault, not the participant's). After the key was added, uploaded alone. Said "checking takes time like 5-7 secs" |
| 2. Check and confirm | With help | About 15 min, with task 3's calendar part | Asked "what each step does". On warning signs, asked what "Fix it" and "check that 911 or care team matches your papers" mean, and why this is useful for an educated person; the facilitator explained. All 14 steps confirmed |
| 3. Changes, evening medicines, calendar | With help | Not recorded | Set reminder times for 4 medicines and downloaded the calendar alone ("downloadable and working good"). Could not find which medicine changed or the evening medicine, even after the hint "try Summary or Schedule"; found both after being told to look at the tags under "Your medicines" on Summary. Answers correct: furosemide; metoprolol succinate ER |
| 4. Ask two questions | Alone | Finished by about 16:53 | Asked 5 questions; "it is working". The questions, the answers and where they came from were not recorded (answers are not stored) |
| 5. Record a symptom and a dose, prepare for the visit | Partly, with help | Not recorded | Could not find where to report the headache; after being pointed to "Add or correct a report", saved it. Stopped before recording the dose: "it is difficult and i feel bore and tired to find things" |

**What confused them** (their words in quotes where useful):
- The interface overall: "needs proper ui as it is confusing", "ui should be simple to understand".
- Finding information: "i cannot find it so it is difficult to find" (which medicine changed, and when to take the evening medicine).
- "more clicks to got to and more typing".
- The warning-signs step wording ("Fix it"; "check that 911 or care team matches your papers").
- Where to report a symptom on Prepare for your visit.
- The facilitator's instruction to type "done" or "stuck" in chat was read as a button in the app
  ("there is no done or stuck"): a problem with how the session was run, not with the app.

**Observed by the facilitator** (screenshots, not said by the participant):
- When scrolling, the top menu bar covers the top of the first card on the warning-signs step.
- The saved symptom shows its time in UTC ("10:00 PM UTC" at about 5 p.m. local time).
- The participant opened the People (aide invite) page, which is not part of any task.
- The top menu has 9 items at laptop width.

**What they didn't trust:** "trust issue is not problem as if we are typing then there is no
point of trust issue".

**Would it help someone just home from hospital:** not recorded (not answered).

**What they said about visit preparation:** not recorded beyond the task notes above.

**Ease of use (1–5):** 2

**Model usage:** 33 calls, estimated $0.1356 (`python -m app.usage_report`; includes the upload,
5 questions and the symptom report).

**What we changed because of this session** (link the PR, or "not changed" and why):
- Not yet.

**Retest after the change** (which tasks were run again, on which PDF, and the result):
- Not yet.

### User 6

- **Date:** 2026-12-06, about 17:29 to 18:02
- **Run by:** Tirth, with Claude Code asking the tasks and questions in chat and checking the
  screen (browser screenshots and database counts, no patient text) after each reply
- **Participant (general description, no name):** student; software engineering intern at a
  biotech company; has read part of discharge papers before and signed them without reading them all
- **Backend:** real (`claude-sonnet-5-5` and `claude-haiku-5-5`)
- **PDF used:** patient 2
- **Started from a fresh state:** yes (old data moved to a dated folder before the session)
- **Device and screen:** laptop, the app in the Claude desktop app's browser pane

Times are approximate, taken from when chat messages were sent.

| Task | Finished alone / with help / not finished | Time | Notes |
|---|---|---|---|
| 1. Sign in and upload | Alone | About 5 min | No problems reported |
| 2. Check and confirm | Alone | About 2 min | All 14 steps confirmed. Did not answer whether they read each step or mostly clicked "Looks right" |
| 3. Changes, evening medicines, calendar | Alone, partly correct | About 4 min | New medicines: "rivaroxaban, acetaminophen, docusate sodium" (matches the app's "New" tags; oxycodone is tagged "Only when needed"). Evening medicine: first "12 days" (the course length); after being asked for the time of day, "once a day, rivaroxaban". The Summary says "in the evening" and that the course ended on Oct 26, 2026. Downloaded the calendar (5 events) without setting reminder times |
| 4. Ask two questions | Alone | Not recorded | Asked "tell me which medicine should i take today??" and got the safe fallback ("I can't answer that safely. Please call your pharmacist."); called it "confusing". Asked "explain my report to me" and got an answer listing the four new medicines, unchanged metformin and the physical therapy and wound-check dates, each tagged "From your papers, page 1" or "page 2" |
| 5. Record a symptom and a dose, prepare for the visit | Alone, partly | Finished by about 17:57 | Saved one symptom report: "had a mild headache this morning and took the morning medicines". The dose went into the symptom text; "Taken and missed doses" stayed empty |

**What confused them** (their words in quotes where useful):
- Questions the app would not answer: "I just ask you, when should I take medicine? That is the one
  thing I think you should know".
- "it was my first time. I did not also fully understood the system".

**What they didn't trust:** "I didn't see anything that I cannot trust because, yeah, you just did
not answer me that only."

**Would it help someone just home from hospital:** yes, "I think this will help many people from
home. Like reminders, medicine reminders, and stuff."

**What they said about visit preparation:** "visit prep page was useful".

**Other suggestions:**
- The "explain my report" answer should include when to take each medicine: "report does not have
  the schedule mentioned there. Otherwise, schedule is the most important thing".
- Show a picture of each medicine: "medicines are like a physical thing … if there is any way to
  showcase the image of the medicine … name is also fine".

**Ease of use (1–5):** not given as a number; said "I think the system is very easy to go through".

**Model usage:** 26 calls, estimated $0.1413 (`python -m app.usage_report`; includes the upload,
3 logged questions and the symptom report).

**What we changed because of this session** (link the PR, or "not changed" and why):
- Not yet.

**Retest after the change** (which tasks were run again, on which PDF, and the result):
- Not yet.

### User 7

- **Date:** 2026-12-06, about 18:22 to 18:35
- **Run by:** Tirth, with Claude Code asking the tasks and questions in chat and checking the
  screen (browser screenshots and database counts, no patient text) after each reply
- **Participant (general description, no name):** student, not in healthcare; has read discharge
  papers or a medicine list before
- **Backend:** real (`claude-sonnet-5-5` and `claude-haiku-5-5`)
- **PDF used:** patient 3
- **Started from a fresh state:** yes (old data moved to a dated folder before the session)
- **Device and screen:** laptop, the app in the Claude desktop app's browser pane

Times are approximate, taken from when chat messages were sent.

| Task | Finished alone / with help / not finished | Time | Notes |
|---|---|---|---|
| 1. Sign in and upload | Alone | About 3 min, with task 2 | No problems reported |
| 2. Check and confirm | Alone | (with task 1) | Went straight on from the upload and confirmed 12 items before reporting task 1 |
| 3. Changes, evening medicines, calendar | Alone | About 3 min | All correct: new medicine "carvedilol"; evening "6pm - carvedilol", "9pm - atorvastatin". Downloaded the calendar without setting reminder times |
| 4. Ask two questions | Alone | About 3 min | "What do I have to take at 6pm?" got "Your reminder times are on your Schedule page. You can also download a calendar file there."; their verdict: "No - it should tell me what medicine I have to take at 6pm". "Which medicine is new?" and "What changed?" were both answered (carvedilol as new), tagged "From your papers, page 1" |
| 5. Record a symptom and a dose, prepare for the visit | With help (two small hints) | About 4 min | Asked "what date should I enter?" (pointed to the line under the date box) and whether to press "Start a new report" or "Review" (told which one saves). Saved one symptom report that included the medicines ("have already taken the morning medicines"); "Taken and missed doses" stayed empty |

**What confused them** (their words in quotes where useful):
- "Language around saving the report or starting a new one. It should be clear, and if reviewing
  should only mention \"Review\"".
- The date field on the report form ("what date should I enter?").

**What they didn't trust:** "i didn't trust the ask agent. Because it did not give me the medicine
I asked for at that time".

**Would it help someone just home from hospital:** "This might help to some extent yes - as it is
a common place to record things".

**What they said about visit preparation:** "Visit Prep is helpful but useful to add any allergies
or medications etc. When it happened can be defaulted to today and should give a disclaimer to set
older date if already happened."

**Review step:** "review step should be clearly shown, as right now it's only below the actual
button. It should have a highlight particularly, or a border which shows that this is the review
part. Or a popup is also fine." (Given as the answer to the question about task 2's review; from
the wording it may describe the visit-prep report preview.)

**Ease of use (1–5):** 4

**Model usage:** 27 calls, estimated $0.0597 (`python -m app.usage_report`; includes the upload,
3 logged questions and the symptom report).

**What we changed because of this session** (link the PR, or "not changed" and why):
- Not yet.

**Retest after the change** (which tasks were run again, on which PDF, and the result):
- Not yet.

## 6. Evidence checklist

| Session | Run by | Done | Record sheet added | Changes made (PR links) |
|---|---|---|---|---|
| User 1 | Vinaya | Feedback recorded; full task results not recorded | Yes | Local technical retest recorded; participant retest pending |
| User 2 | Vinaya | Feedback recorded; full task results not recorded | Yes | Local fixes; participant retest pending |
| User 3 | Nikhil | | | |
| User 4 | Nikhil | | | |
| User 5 | Tirth | Yes, 2026-12-06 | Yes | Not yet |
| User 6 | Tirth | Yes, 2026-12-06 | Yes | Not yet |
| User 7 | Tirth | Yes, 2026-12-06 | Yes | Not yet |

For the submission, also summarise across all five sessions:
- [ ] At least five distinct external people, synthetic data only
- [ ] Which tasks were completed, across all sessions
- [ ] The most common points of confusion
- [ ] What changed because of feedback, with PR links
- [ ] Any feedback not acted on, and why
- [ ] Model usage and cost for sessions on the real backend, added to the cost ledger
