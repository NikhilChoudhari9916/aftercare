# ADR-0076: The patient's own schedule is a source answers may cite

- **Status:** Accepted by the project owner's instruction, 2026-12-12 (team review pending)
- **Date:** 2026-12-12
- **Deciders:** Nikhil (owner), built with Claude
- **Supersedes:** in part ADR-0063 (`get_schedule` is "never citable evidence") and ADR-0042 (the
  patient's reminder times are kept apart from answers)

## Context

On the hosted demo, "What do I take today?" went to the schedule agent, which could cite only the
papers. The patient's schedule, built by code from the confirmed papers and the reminder times
they chose, was context it could not cite. The agent searched the papers until it hit the
six-call limit, and the patient got "I can't answer that safely. Please call your pharmacist."
The owner decided that the agents may answer from the patient's own schedule.

## Decision

1. **`get_schedule` returns a plain summary**, written by code from the schedule code built:
   - today's date;
   - each time of day with its medicines, dose, the papers' frequency and any last day;
   - medicines taken only when needed, those with no reminder time yet, stopped or finished ones,
     and courses waiting for a last day;
   - the visits.

   The summary is the source **[S1]**, tagged **"From your schedule"** and outlined in the UI so
   it never looks like the papers.
2. **Schedule agent prompt v2:** for what to take today, now, at a time of day, or when the
   reminders are, the agent reads the schedule first and answers from [S1], saying it is the
   patient's schedule. What the papers say about timing is still cited from the papers [D#].
   Clock times and last days come only from [S1].
3. **Checks:**
   - the validators already accepted `[S#]` for times;
   - the last gate accepts a schedule sentence only if the agent read the schedule, and a
     schedule sentence may use no condition word;
   - the claims check (support prompt v3) judges each schedule sentence against the schedule
     text, and refuses one that credits a reminder time to the papers.

## Consequences

- "What do I take today?" is answered from the schedule instead of ending in the fallback.
- The answer reflects the patient's own choices (ADR-0075 makes their edits part of the schedule
  too), labelled as theirs.
- Live Haiku check (2026-12-12, one run each): T4, T5, T6, A3, P2-T6 and TRAP-1 all took the
  right action; the schedule agent read the schedule for the timing questions. Not yet the full
  three-run comparison.
- The server's clock decides "today": the server must run in the patients' time zone.
