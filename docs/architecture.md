# Architecture

The overview diagram is in the [README](../README.md#architecture-at-a-glance). How this maps to the Assignment 3 deck (what is MVP and what is later) is in [assignment-3-mapping.md](assignment-3-mapping.md). This page goes one level deeper. Why each choice was made is in [`decisions/`](decisions/README.md); the rules are in [`CLAUDE.md`](../CLAUDE.md).

## The core rule

**Agents decide how to answer. Fixed code decides whether safety checks run.** No agent can skip, call, or change the safety gate or the validators, and no agent can write patient data (ADR-0004).

## Question pipeline

Checked against `app/agents/question_graph.py` on `main` at commit `b405288` (2026-12-01). The first version of this page drew an orchestrator with schedule and summary agents and a memory step. Those are not built (see [`backend-scope.md`](backend-scope.md), group E): today there is a router and **one** tool-using agent.

```mermaid
flowchart TD
    q["Patient question"] --> gate{"Safety gate<br/>rules + small model, run 3 times"}
    gate -->|"Tier 1: possible emergency"| t1["Fixed 911 message<br/>no AI text"]
    gate -->|"papers changed and need checking"| chg["Fixed 'changes need checking' reply"]
    gate -->|"Tier 2 or 3"| pre{"Plain cases<br/>answered by code"}
    pre -->|"'it' with no medicine named"| clar["Fixed clarifying question"]
    pre -->|"plain 'what is X for?'"| fda["Papers' purpose, or the FDA label's<br/>indications, word for word"]
    pre -->|"anything else"| rt["Router (small model)<br/>medicine, schedule or out of scope"]
    rt -->|"schedule"| sched["Fixed pointer to the Schedule page"]
    rt -->|"out of scope"| oos["Fixed out-of-scope reply"]
    rt -->|"medicine"| agent["Medication agent (tool loop)<br/>3 read-only tools, patient-scoped"]
    agent --> val{"Validators<br/>then paper-support check"}
    val -->|"fail once"| agent
    val -->|"pass"| last{"Last gate (code)<br/>cited sources are original paper passages"}
    val -->|"fail twice"| fb["Safe fallback<br/>(code list for a list question)"]
    last -->|"pass"| ans["Short answer with source tags,<br/>original wording shown beneath"]
    last -->|"blocked"| cv["Fixed 'could not verify' reply"]
    ans -.-> alert["Alert email to an aide<br/>if the patient chose it"]
    t1 -.-> alert

    classDef safe fill:#faece7,stroke:#993c1d,color:#4a1b0c
    classDef ai fill:#e1f5ee,stroke:#0f6e56,color:#04342c
    classDef code fill:#f1efe8,stroke:#5f5e5a,color:#2c2c2a
    class gate,val,last,t1,fb,cv,chg safe
    class rt,agent ai
    class q,pre,clar,fda,sched,oos,ans,alert code
```

- **Tiers:** Tier 1 gets the fixed 911 text. Tier 2 answers lead with the care team name and phone number, including every reply that code writes. Tier 3 gets a normal grounded answer. If the classifier fails, the default is Tier 2, never Tier 3 (ADR-0005, ADR-0061).
- **Agent limits:** at most 6 tool calls per question, depth 1, a 30-second agent loop, one 40-second deadline for all the question's model calls, read-only tools, and every call logged without patient text. On any limit, the safe fallback is returned (ADR-0008, ADR-0058).
- **Validators:** check every cited ID was retrieved, doses and names match the confirmed profile, no dose-change advice or diagnosis, short and plain wording, and the care team line on Tier 2. One regeneration is allowed, then the fallback.
- **Last gate and evidence:** the model's answer is shown only if every source it cites is a verified original passage of this patient's papers and it uses no condition or symptom word the passages do not use; the cited passages are shown beneath it (ADR-0059). `ANSWER_RELEASE=excerpts` switches to original excerpts only (ADR-0046).
- **List questions** ("which is new?", "what are my medicines?") go through the same agent; code checks the answer names every medicine and shows a list from the original rows if not (ADR-0061).
- **Not drawn because not built:** an orchestrator, a schedule agent, a summary agent, a diet agent, and long-term memory. The question flow keeps only a short conversation memory for the session (`app/memory/session.py`).

## Upload pipeline

Fixed steps, no agents:

1. Upload and text check. Scanned PDFs with no text layer get a friendly rejection (ADR-0007).
2. AI extraction into a structured list, with a source quote for every item.
3. Code checks that each quote really appears in the document, then fixes abbreviations (BID, TID, PRN and similar).
4. The patient confirms, edits, or removes each item, one step at a time, with its page number in the papers (ADR-0052, ADR-0056). Every edit keeps its before and after. Nothing unconfirmed is ever used.
5. The profile is saved as a new version.
6. Indexing: the confirmed papers are cut into chunks and indexed for hybrid search: BM25 plus a per-patient FAISS index (ADR-0028). There is no stored enrichment step: no RxNorm, label or MedlinePlus data is saved at upload. The FDA label is fetched only when a plain "what is it for?" question needs it (ADR-0048). Lines that talk to an AI are flagged at upload and left out of search and of the extracted list (ADR-0031, ADR-0053), and lines with a dose that no extracted item covers are flagged for the patient to look at (ADR-0051).

## Where AI is used

| Uses AI | Plain code |
|---|---|
| Reading the PDF into a structured list | Checking quotes against the document |
| Answering questions (and checking that an answer is supported) | The summary, the schedule and the `.ics` calendar file (ADR-0040) |
| The safety classifier (alongside keyword rules) | The safety gate's final decision and the 911 message |
| Reading a time from a sentence the patient typed (code checks it; ADR-0057) | The validators and the last gate |

## Trust and privacy boundaries

- **Sign-in:** Google, identity only. Every request needs a signed-in user with a role on the patient: the patient (owner), or an invited aide who can see the schedule only (ADR-0021, ADR-0060).
- **Deletion:** a patient can delete their data (`DELETE /patients/{id}?confirm=true`), and a cleanup run (off by default) deletes it 30 days after discharge (ADR-0062).
- **Storage:** local disk and SQLite for development; nothing leaves the machine except calls to Claude, openFDA, and the mail server that sends an aide's alert email (and RxNorm only if its tool is switched on, which it is not in Ask). S3 only for the final demo (ADR-0013, ADR-0020).
- **Every query filters by `patient_id` first**, so one patient's question can never retrieve another patient's papers.
- **Synthetic data only.** No real patient data, keys, or secrets in the repository (ADR-0017).
