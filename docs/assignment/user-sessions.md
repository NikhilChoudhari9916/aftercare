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

## 6. Evidence checklist

| Session | Run by | Done | Record sheet added | Changes made (PR links) |
|---|---|---|---|---|
| User 1 | Vinaya | | | |
| User 2 | Vinaya | | | |
| User 3 | Nikhil | | | |
| User 4 | Nikhil | | | |
| User 5 | Tirth | | | |

For the submission, also summarise across all five sessions:
- [ ] At least five distinct external people, synthetic data only
- [ ] Which tasks were completed, across all sessions
- [ ] The most common points of confusion
- [ ] What changed because of feedback, with PR links
- [ ] Any feedback not acted on, and why
- [ ] Model usage and cost for sessions on the real backend, added to the cost ledger
