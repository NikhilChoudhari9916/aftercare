# ADR-0075: What the patient enters is taken as the truth

- **Status:** Accepted by the project owner's instruction, 2026-12-12 (team review pending)
- **Date:** 2026-12-12
- **Deciders:** Nikhil (owner), built with Claude
- **Supersedes:** in part ADR-0066 and ADR-0046 (an edited item is withheld from the profile,
  schedule, calendar and answers, and the papers' passages naming it are hidden), and the
  patient-facing wording of the edit history

## Context

Testing the hosted demo, the owner opened papers that gave "Prednisone 40 mg daily x 5 more
days" and "Azithromycin 250 mg daily x 3 more days" without a last day, and added the last days
on the confirmation screen. Under ADR-0066:
- both medicines disappeared from the schedule, so they got no reminders, the reason the patient
  added the dates;
- the calendar download stopped until the edits were "reviewed";
- the medicine-list tool refused, because any edit made the list incomplete, so "What do I take
  today?" ended in "I can't answer that safely. Please call your pharmacist.";
- the Summary, Schedule and visit-prep pages showed the internal audit record ("Originally
  extracted end date (check against the document): null …"), and visit prep found no visits.

Filling in a gap and contradicting the papers were treated the same, and both as a dispute. The
owner decided: "When the user has entered it, then it must be taken as the truth."

## Decision

1. **An edited item stays, with the patient's values**, in the profile, the summary, the
   schedule, the calendar file and the agents' tools. Only an item the patient removed is gone.
2. **Nothing is blocked by an edit.** The calendar downloads, reminders can be set, and Ask
   answers without the old "changed details are not used" note. The one exception is unchanged:
   a legacy profile whose edit history is missing still withholds everything (ADR-0066), because
   nothing in it can be trusted.
3. **Honest labels stay.** Each change is shown in plain words ("Prednisone: you added the last
   day, Thursday, December 17, 2026. Your papers say: '…' (page 1).") on the Summary ("Your
   changes", last) and the Schedule. An old value is said to be "as AfterCare read it", so an
   extraction mistake is never presented as the papers' words. The agents' profile text lists the
   changes and says never to credit them to the papers, and the existing claims check still
   blocks an answer that does.
4. **Search hides less.** An original passage is hidden only where it names a removed item or
   states a value the patient replaced (a different dose, for example). A gap the patient filled in
   hides nothing, so that medicine's lines stay searchable and the medicine-list tool works.
5. **Visit prep** shows one calm line when a visit cannot be quoted word for word, not one alarm
   per visit, and no longer repeats the edit history.

## Consequences

- Fixes the missing medicines on the Schedule and the "What do I take today?" fallback when the
  cause was an edit.
- The patient can enter a wrong value and the app will use it. This is the owner's choice; the
  label and the papers' own words beside it are the safeguard.
- An answer still cannot cite the patient's entry as a source: "From your schedule" evidence is
  the next decision (see `DEMO_FEEDBACK.md`, item 6).
- Tests that encoded ADR-0066's withholding now check the new rule. Every check that an edit is
  never credited to the papers, and that a replaced paper value stays out of answers, is kept.
