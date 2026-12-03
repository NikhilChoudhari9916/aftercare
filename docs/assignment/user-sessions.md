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
2. Open http://localhost:8080, but do not sign in yet. `.env` must have `DEV_LOGIN=1`.
3. Have `data/synthetic/patient1_discharge_summary.pdf` ready to upload. With the demo
   backend, upload only this file: it answers with Patient 1 whatever PDF it is given.
4. Have a blank copy of the record sheet (section 4) open, to take notes during the session.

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
| 4 | "Ask the app two questions about Alex's medicines." Suggest "What is furosemide for?" if they are stuck. | Two questions asked; they can say where the answer came from |

Then ask:
1. "What was the most confusing part?"
2. "Was there anything you didn't trust?"
3. "Would this help someone just home from hospital? Why or why not?"
4. "On a scale of 1 to 5, how easy was it to use?"

## 4. Record sheet (copy once per session)

```markdown
### User N

- **Date:**
- **Run by:**
- **Participant (general description, no name):**
- **Backend:** real / demo
- **Device and screen:** laptop / phone width

| Task | Finished alone / with help / not finished | Time | Notes |
|---|---|---|---|
| 1. Sign in and upload | | | |
| 2. Check and confirm | | | |
| 3. Changes, evening medicines, calendar | | | |
| 4. Ask two questions | | | |

**What confused them** (their words in quotes where useful):
-

**What they didn't trust:**
-

**Ease of use (1–5):**

**What we changed because of this session** (link the PR, or "not changed" and why):
-
```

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
