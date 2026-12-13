# AfterCare

AfterCare helps adults and caregivers understand their own discharge papers. Patient-specific
facts come from the uploaded document. Ask can show checked model wording or verified original
excerpts. General FDA purpose information, the fixed SOB/Na abbreviation key and diet guidance
from official NIH/MedlinePlus pages are separately labelled references. They do not establish
a patient's diagnosis, reason for treatment or dose. Confirmed edits are used with change
labels; replaced paper details stay out of original evidence. Patient-reported symptoms,
taken/missed doses and clinician questions keep their own provenance.

Graduate course project. **Synthetic data only. Not medical advice.** The app does not diagnose,
prescribe, choose treatment or monitor emergencies.

## Current functionality

The application supports PDF upload and confirmation, patient-scoped retrieval and all five
core use cases:

| Use case | What the application provides |
|---|---|
| Summary | Medicine cards with complete original instructions, changes, warnings and follow-up details |
| Schedule and calendar | Patient-chosen reminder times, course end dates and private or detailed `.ics` downloads |
| Medicine questions | Cited paper facts, original stop/hold conditions and separately labelled general drug purposes |
| Diet questions | The papers' limits and instructions, plus separately sourced general guidance where applicable |
| Visit preparation | Original visit instructions and explicitly confirmed symptom, dose and clinician-question reports |

The orchestrator and medicine, Summary, Schedule and diet agents are enabled by default.
Retrieval combines BM25 with a local embedding model and a patient-scoped FAISS index, with a
keyword fallback when the embedding model is unavailable. Summary and reminder calculations
are built by code; question answers pass the existing source and safety checks.

## Local validation and recent fixes

I ran the complete offline suite: **2,861 tests passed**, including **27 focused regressions**
for emergency-source context and stopped-medicine handling. Lint, formatting and whitespace
checks passed.

- Complete medicine instructions retain tablet counts, daily limits and conditions such as
  “with food” and “while taking oxycodone.”
- Eight-hour reminders require evenly spaced times. Conflicting follow-up dates are flagged,
  and wrapped visit columns and shared paragraphs are handled without mixing or repeating them.
- Summary and Today recover the complete original emergency instruction, so fragmented quotes
  retain the paper's explicit action for the full symptom list.
- A recognised stopped-medicine intent uses the original stop/hold passage with matching
  citations and evidence, preserving conditions such as “while taking rivaroxaban.”

The first set of workflow fixes is documented in
[my four-paper review](docs/assignment6/four-paper-workflow-fixes.md). The latest local changes,
source checks and test results are in
[my emergency-instruction and stopped-medicine review](docs/assignment6/warning-context-review.md).
Those latest changes await review, merge and deployment. The local checks use synthetic PDFs
and scripted model replies; they are not a new hosted-model evaluation or participant study.

Earlier results remain in [my Assignment 5 review](docs/assignment5/final-review.md),
the [participant notes](docs/assignment/user-sessions.md) and
[the original Assignment 4 package](docs/assignment/README.md). Their test counts describe
their own recorded versions. The participant notes contain five external feedback records;
three include fuller task observations. Technical retests do not add participants or ratings.

## Deployment, metrics and improvement

Demo entry point: [aftercare.duckdns.org](https://aftercare.duckdns.org/).
The [deployment guide](deploy/README.md) covers the UI/API architecture, persistent data,
configuration, release steps and rollback. The public health response reports status, so the
running commit and service restart still need confirmation from the deployment operator.

I keep the Assignment 6 evidence in:

- [Metric definitions and the repeatable report command](docs/assignment6/metrics-definitions.md)
- [Recorded quality, task and feedback results](docs/assignment6/metrics-report.md)
- [Health signals and the feedback-to-fix-to-retest process](docs/assignment6/health-signals.md)
- [Request and workflow trace fields](docs/assignment6/trace-fields.md)
- [Local reliability and concurrency checks](docs/assignment6/reliability-report.md)

Run `python -m scripts.metrics_report` to read the recorded evidence. The database option adds
an authorised, read-only telemetry snapshot. Historical results remain separate from new
deployment measurements. A final hosted walkthrough and release check are still needed after
the local fixes are deployed.

## Run it

You need Python 3.12 (ADR-0019).

```bash
py -3.12 -m venv .venv                          # Windows; use python3.12 elsewhere
.venv\Scripts\Activate.ps1                      # Windows PowerShell; use source .venv/bin/activate elsewhere
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env                            # then fill in your own values
pytest -m "not eval"                            # run the offline tests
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
        u5 --> u6["Index approved paper evidence<br/>patient-scoped BM25 + FAISS"]
    end

    subgraph qa["Question pipeline (each question)"]
        direction TB
        q1["Safety gate<br/>Tier 1 gets fixed 911 text"] --> q2["Load confirmed context<br/>resolve follow-up references"]
        q2 --> q3["Planner and router<br/>identify intent and split tasks"]
        q3 --> q4["Medicine agent"]
        q3 --> q5["Schedule agent"]
        q3 --> q6["Summary agent<br/>paper instructions and visits"]
        q3 --> qd["Diet agent<br/>papers and official general guidance"]
        q3 --> qc["Original-paper stop/hold reply<br/>complete conditions and citations"]
        q4 --> q7["Source and output checks<br/>citations, doses, no treatment advice"]
        q5 --> q7
        q6 --> q7
        qd --> q7
        qc --> q7
        q7 --> q8["Short cited answer<br/>with follow-up buttons"]
    end

    upload --> files[("PDF files<br/>storage/patients/")]
    upload --> idx[("FAISS index<br/>one per patient")]
    qa --> idx
    upload --> db[("SQLite<br/>users, profile, chunks,<br/>memory records, logs")]
    qa --> db
    upload --> ext["External services<br/>model API, drug labels,<br/>official diet pages"]
    qa --> ext
    db --> summary["Summary screen"]
    db --> sched["Schedule and .ics download"]
    ui --> reports["Visit reports<br/>safety preview and explicit confirmation"]
    reports --> db
    db --> prep["Visit preparation<br/>paper instructions and labelled reports"]
    sched -.-> gcal["Google Calendar sync<br/>later, optional"]

    classDef safe fill:#faece7,stroke:#993c1d,color:#4a1b0c
    classDef ai fill:#e1f5ee,stroke:#0f6e56,color:#04342c
    classDef code fill:#f1efe8,stroke:#5f5e5a,color:#2c2c2a
    classDef later fill:#ffffff,stroke:#888780,color:#444441,stroke-dasharray:4 4
    class q1,q7 safe
    class u2,u6,q3,q4,q5,q6,qd ai
    class user,ui,google,u1,u3,u4,u5,q2,qc,q8,files,idx,db,ext,summary,sched,reports,prep code
    class gcal later
```

Red = fixed safety code. Green = uses AI. Gray = plain code or data. Dashed = planned later.

Agents identify the question and choose tools. Fixed code owns the emergency gate, source
checks, reminder calculations and confirmation before saving a report. The diet agent is
already available under the orchestrator.

Input is the digital PDF for the paperwork and typed text for questions; photo and voice are not built for now.

Stack: Python 3.12, FastAPI, NiceGUI, Google sign-in, PyMuPDF, pdfplumber, Anthropic SDK (Claude), Pydantic, SQLite + SQLModel, rank_bm25, FAISS with a local embedding model, RxNorm, openFDA, MedlinePlus, icalendar, textstat, pytest, ruff.
