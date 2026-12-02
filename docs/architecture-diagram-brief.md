# Brief for generating the AfterCare architecture diagram

Paste everything below the line into the diagram tool. Attach the icon files if it accepts uploads.

*Refreshed 2026-12-01 against `main` at commit `b405288`. The first version drew a schedule agent, a label tool in the answer agent and a step trail; none of them is in the code, so they were removed. Aide invites and the model-written answer with its checks are built and were added.*

---

## Task
Create ONE professional architecture diagram for a university AI-applications project. Audience: course instructors and classmates, shown on a slide (16:9) and printed. It must be readable from the back of a room and show how the whole system works end to end.

## What the system is
**AfterCare** helps adults and their caregivers understand their own hospital discharge papers in the first 30 days at home. A patient uploads a digital PDF, checks what the AI extracted, then gets a plain-language summary, a medicine schedule with a calendar file, and short **cited** answers to questions. The patient can also invite an **aide** who sees the schedule and, if the patient chooses, gets an email when a question may be an emergency. It explains; it never diagnoses, prescribes, or tells anyone to start, stop, skip or change a medicine. All data is synthetic.

## Layout
Left to right, in four horizontal lanes (swimlanes), labelled on the left:
1. **Browser** (the patient or an aide)
2. **Backend** (our code)
3. **AI models** (Anthropic Claude)
4. **Data and outside services**

Draw two numbered flows. Put **Flow A: Upload** on top and **Flow B: Question** below it, both reading left to right, sharing the same lanes. Use arrows with short labels. Keep it to about 25 boxes. Font at least 14 pt. Title: "AfterCare: end-to-end workflow".

## Colour code (include a small legend)
- **Blue** = a call to an AI model.
- **Orange** = fixed safety code that no AI can skip or change. Draw a bold outline around these.
- **Green** = plain deterministic code (no AI).
- **Grey** = data stores.
- **Purple** = outside public services.

## Flow A: Upload (fixed steps, orchestrated with LangGraph)
1. Patient signs in (Google sign-in, identity only) and uploads a **PDF**.
2. **Text check** (PyMuPDF): scanned PDFs with no text are rejected.
3. **Extraction** (Claude Sonnet 5.5): fills a structured profile; every item carries an exact quote from the papers.
4. **Quote check** and **abbreviation clean-up** (plain code).
5. **Patient confirmation** (a human step: confirm, edit, or remove each item). Mark it clearly as human-in-the-loop. Nothing unconfirmed is ever used.
6. Save the versioned **profile** to the database, then **chunk and index** the papers (one search index per patient).
7. From the confirmed profile, plain code (green, no AI) produces the **Summary**, the **Medicine schedule**, and the **Calendar (.ics) download**. The patient can set their own reminder times.

## Flow B: Question (a LangGraph state graph)
1. **Safety gate** (orange, fixed code, runs first): keyword rules plus the patient's own warning signs, plus a **Claude Haiku 5.5** classifier run 3 times (most severe wins). Three outcomes: **Tier 1 emergency** goes straight to a fixed "call 911" message with NO model and no search (draw this as a bypass arrow to the answer); **Tier 2** forces the care-team phone number to lead the answer; **Tier 3** continues normally.
2. **Router** (Claude Haiku): decides the task: *medicine*, *schedule*, or *out of scope*, and the question is first rewritten by code so "it" becomes the named medicine. A *schedule* question gets a fixed reply that points to the Schedule page; an *out of scope* question gets a fixed reply. If the router fails, it defaults to the medication agent. (Before the router, two plain cases are answered by code: a question about "it" with no medicine named gets a clarifying question, and a plain "what is X for?" gets the start of the FDA label's "indications and usage", shown word for word as general information.)
3. **Medication agent** (Claude Sonnet 5.5, a tool-using loop; limits: at most 6 tool calls, 30 s, one deadline of 40 s for all model calls in a question, no agent calls another agent). It is the only answering agent. Its tools, all read-only and scoped to one patient:
   - `get_confirmed_medicines`
   - `search_patient_document` (the patient's own confirmed papers)
   - `read_original_medicine_entries` (the whole medicine list from the original pages; used for "which is new?" and "what are my medicines?")
   Show a **Tool registry** box between the agent and the data (tools are described in the MCP style: name, description, JSON schema, structured result). The registry also holds `get_schedule`, `search_fda_label` and `lookup_rxnorm`, but the agent is not given them.
4. **Output checks** (orange, fixed code, after every answer; the agent cannot call or skip them):
   - **Validators:** every cited source was retrieved; every fact has a citation; doses, times and medicine names match the patient's confirmed profile; no dose-change advice; no diagnosis; short and at a 6th-grade reading level; Tier 2 includes the care-team contact.
   - **Paper-support check** (a second model reads the answer against the cited passages).
   - **Last gate** (code): every cited source is a verified original passage of this patient's papers, and the answer uses no condition or symptom word that those passages do not use.
   - **If a check fails: retry once with the reason; if it fails twice (or the last gate blocks it): a fixed "could not verify" or safe fallback reply.** For a list question, code instead shows a list built from the original medicine rows, and it also replaces a model answer that leaves a medicine out. Draw the retry as a loop arrow and the fallback as a second exit.
5. **Answer** shown in the browser: the model's short answer with small source tags ("From your papers, page 2"), the **original wording of the cited passages beneath it** ("See the original wording in your papers"), and follow-up question buttons chosen from a fixed list. The fixed FDA purpose reply carries the tag "From the drug label". (There is no step trail in the app; do not draw one.)
6. **Aide alert** (a side branch after the patient has their own reply): if the safety gate found a possible emergency (or, if the patient chose that too, a question that needs the care team soon), and the patient has turned alerts on for an aide, an email with no health details goes to that aide, by SMTP or, with no mail settings, to a file in `outbox/`.

## Data and outside services (lane 4)
- **Database (SQLite):** profiles, search chunks, reminder plans, aide invitations and access, and two logs that store IDs and counts only and no patient text: a question log and a model-usage record (tokens and estimated cost per call).
- **File storage:** uploaded PDFs and the per-patient search index. A cleanup job (off by default) deletes a patient's rows, files and index on request (`DELETE /patients/{id}?confirm=true`) and 30 days after discharge; draw it as a small side box on this lane if there is room, labelled "delete on request or after 30 days".
- **Per-patient hybrid search:** keyword search (BM25) plus meaning search (local embedding model with FAISS), merged by reciprocal rank fusion; always filtered to the one patient.
- **openFDA** (drug labels): a public API, cached for a week, called only for a plain "what is it for?" question about one of the patient's confirmed medicines. **RxNorm** (drug names) has a client and a tool in the code, but the RxNorm tool is switched off in Ask, so do not draw it as part of the question flow.
- Technology labels to show (with icons if provided): NiceGUI (web UI), FastAPI (backend), LangGraph (orchestration), Claude (Anthropic), SQLite, FAISS, PyMuPDF, Google sign-in, and an email (SMTP) box for the aide alert.

## One callout box on the diagram
**"Agents decide HOW to answer. Fixed code decides WHETHER the safety checks run."**

## Do NOT draw
Voice or speech input, photo or OCR upload, long-term memory (symptom and dose logs, visit prep), an orchestrator agent, a schedule agent, a summary agent, a read-aloud button, a "Delete my data" screen (awaiting merge), cloud hosting, Postgres, or any real patient data. These are not built (or not merged).

## Output
1. A PNG at 1920x1080 with a white background.
2. An editable source (SVG, draw.io, or PowerPoint) so we can adjust labels.
3. A one-sentence caption for the slide.

Use the attached icons for the technologies where provided; put JPEG icons on white rounded tiles so they do not show white boxes on coloured backgrounds. Where an icon is missing, use a plain labelled box.
