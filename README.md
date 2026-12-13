# AfterCare

AfterCare helps adults and caregivers understand their own discharge papers. Patient-specific
facts come from the uploaded document. Ask can show checked model wording or verified original
excerpts. General FDA purpose information and the fixed SOB/Na abbreviation key are separately
labelled references; they do not establish a patient's diagnosis, reason for treatment or dose.
Edits stay separate from original evidence and block clinical answers while review is needed.

Graduate course project. **Synthetic data only. Not medical advice.** The app does not diagnose,
prescribe, choose treatment or monitor emergencies.

## Current local status

The candidate includes PDF reading and confirmation, LangGraph question handling, per-patient
retrieval, Summary, deterministic Schedule/calendar, Ask, confirmed reports and visit preparation.
It also includes the first-time participant improvements and bounded original-versus-edited
comparisons. The evaluated setup uses BM25, checked model wording and specialist agents off.

The current offline suite passed **2,286 tests**. Live results, failed/partial answers, browser
checks and remaining limits are in
[my Assignment 5 review](docs/assignment5/final-review.md). Older Assignment 4 material is kept in
[its original package](docs/assignment/README.md). Earlier test counts belong to their recorded
versions; the current verification count is listed in the Assignment 5 review.

The [participant notes](docs/assignment/user-sessions.md) contain feedback records for five
external participants. Users 1 and 2 have feedback-only records, with no recorded task times or
ratings; Users 5–7 have fuller task records. Technical retests do not count as new participants.
The final slides/document and participant retests remain separate submission work. Local tests
and matching source hashes do not imply a merge, deployment or clinical approval.

## Run it

You need Python 3.12 (ADR-0019).

```bash
py -3.12 -m venv .venv                          # Windows; use python3.12 elsewhere
.venv\Scripts\Activate.ps1                      # Windows PowerShell; use source .venv/bin/activate elsewhere
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env                            # then fill in your own values
pytest                                          # run the tests
uvicorn app.main:app --port 8000                # start the backend; try http://localhost:8000/health
python -m ui.main                               # in a second terminal: the web page at http://localhost:8080
```

No API key? `python scripts/demo_backend.py` runs the backend with a scripted fake model, and `DEV_LOGIN=1` in `.env` gives test sign-in buttons. Real Google sign-in needs your own Google test client in `.env`. Steps for all of this are in [`TEAM_SETUP.md`](TEAM_SETUP.md). The page only listens on `127.0.0.1`; set `UI_HOST` to change that.

Never commit `.env`. Lint and format checks are `ruff check .` and `ruff format --check .`.

## Final notebook

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/NikhilChoudhari9916/aftercare/blob/main/notebooks/aftercare_final.ipynb)

[`notebooks/aftercare_final.ipynb`](notebooks/aftercare_final.ipynb) runs the real backend on a synthetic patient, from upload to cited answers, the orchestrator, traces and the busy limit. It uses free scripted models by default (no key, no cost) and runs in Colab (*Runtime → Run all*) or locally. Outputs are saved, so it can be read without running it.

## Start here

| File | What it is |
|------|------------|
| [`TEAM_SETUP.md`](TEAM_SETUP.md) | Get your machine ready (about 15 minutes) |
| [`docs/handoff.md`](docs/handoff.md) | What is done, what is not, and what to pick up next |
| [`CLAUDE.md`](CLAUDE.md) | Scope, architecture, safety design, storage, coding rules (sections 1–19) |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Branches, commits, pull requests, reviews, who owns what |
| [`docs/roadmap.md`](docs/roadmap.md) | Sprint plan, who does what, and the open design findings |
| [`docs/architecture.md`](docs/architecture.md) | The two pipelines in detail |
| [`docs/decisions/`](docs/decisions/README.md) | Every project decision, why it was made, and its history (ADRs) |

## Architecture at a glance

```mermaid
flowchart TD
    user["Patient or aide"] --> ui["NiceGUI web app<br/>calls FastAPI over HTTP"]
    ui <-->|"sign-in, identity only"| google["Google"]
    ui --> upload
    ui --> qa

    subgraph upload["Upload pipeline (runs once)"]
        direction TB
        u1["Upload and text check"] --> u2["AI extraction<br/>with source quotes"]
        u2 --> u3["Quote check and cleanup"]
        u3 --> u4["Patient confirms"]
        u4 --> u5["Profile saved<br/>versioned, per patient"]
        u5 --> u6["Enrich and index<br/>RxNorm, FDA, MedlinePlus, BM25 + FAISS"]
    end

    subgraph qa["Question pipeline (each question)"]
        direction TB
        q1["Safety gate<br/>Tier 1 gets fixed 911 text"] --> q2["Load memory<br/>session + this user's records"]
        q2 --> q3["Orchestrator agent<br/>picks task, rewrites question"]
        q3 --> q4["Medicine agent"]
        q3 --> q5["Schedule agent"]
        q3 --> q6["Summary agent<br/>papers, terms, diet, visit prep"]
        q4 --> q7["Validators<br/>citations, doses, no advice"]
        q5 --> q7
        q6 --> q7
        q7 --> q8["Short cited answer<br/>with follow-up buttons"]
        q8 --> q9["Save confirmed facts only"]
    end

    upload --> files[("PDF files<br/>storage/patients/")]
    upload --> idx[("FAISS index<br/>one per patient")]
    qa --> idx
    upload --> db[("SQLite<br/>users, profile, chunks,<br/>memory records, logs")]
    qa --> db
    upload --> ext["External APIs<br/>Claude, FDA, MedlinePlus"]
    qa --> ext
    db --> summary["Summary screen"]
    db --> sched["Schedule and .ics download"]
    sched -.-> gcal["Google Calendar sync<br/>later, optional"]

    classDef safe fill:#faece7,stroke:#993c1d,color:#4a1b0c
    classDef ai fill:#e1f5ee,stroke:#0f6e56,color:#04342c
    classDef code fill:#f1efe8,stroke:#5f5e5a,color:#2c2c2a
    classDef later fill:#ffffff,stroke:#888780,color:#444441,stroke-dasharray:4 4
    class q1,q7 safe
    class u2,q3,q4,q5,q6,summary ai
    class user,ui,google,u1,u3,u4,u5,u6,q2,q8,q9,files,idx,db,ext,sched code
    class gcal later
```

Red = fixed safety code. Green = uses AI. Gray = plain code or data. Dashed = planned later.

Agents decide *how* to answer; fixed code decides *whether* safety checks run. Diet and physiotherapy agents will plug in under the orchestrator later.

Input is the digital PDF for the paperwork and typed text for questions; photo and voice are not built for now.

Stack: Python 3.12, FastAPI, NiceGUI, Google sign-in, PyMuPDF, pdfplumber, Anthropic SDK (Claude), Pydantic, SQLite + SQLModel, rank_bm25, FAISS with a local embedding model, RxNorm, openFDA, MedlinePlus, icalendar, textstat, pytest, ruff.
