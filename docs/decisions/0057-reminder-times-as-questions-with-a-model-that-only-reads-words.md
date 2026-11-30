# ADR-0057: Reminder times are asked as questions, and a model may only read the patient's words

- **Status:** Accepted by the project owner's request, 2026-11-30. Teammate review is still needed.
- **Date:** 2026-11-30
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It adds one narrow exception to the rule "never let the LLM compute schedules,
  doses, or dates" (`CLAUDE.md` section 14, ADR-0040, ADR-0042), described below.

## Context

The "Set up your reminders" form showed one time box for every medicine. For a patient with six
medicines that is six boxes to fill in, and most of them are the same few times of day. The owner asked
for it to read as a question ("When do you usually take your morning tablets, so I can set your
reminders?") with a dropdown, and asked whether a model could help.

The project rule is that schedules, doses and dates are computed by code, never by the model. The
schedule and the calendar file stay that way. What a model can safely do is read a sentence the patient
typed and say what clock time it contains, which is the patient's own choice written in their own words.

## Decision

- **The form asks one question for each part of the day.** Medicines whose papers fix how many times a
  day are grouped by the part of the day each dose belongs to (morning, midday, evening, bedtime). The
  question is *"When do you usually take your morning medicines, so I can set your reminders?"*, with the
  medicines named under it and a dropdown of times in 30-minute steps, starting on the patient's earlier
  choice or the usual time. A medicine taken twice a day is in two groups.
  "One of these at a different time?" opens a dropdown for a single medicine. A medicine the papers leave
  open ("take as directed") keeps its own question with time boxes, because there is no part of the day to
  group it under. A time typed in the old form that is not on the dropdown is kept as that medicine's own,
  not changed.
- **Question wording and groups are built by code.** The question text, the names under it and the
  dropdown times are never written by a model, so a model cannot name the wrong medicine or sound like
  advice.
- **An optional "or tell me in your own words" box** beside the dropdown. The patient's sentence goes to a
  small model (the fast model, a few hundred tokens) with only the part of the day and that sentence. It
  returns a 24-hour time or nothing. It never sees the papers, the medicines or the schedule, and never
  chooses a default.
- **Code decides what to do with the answer.** `app/summary/reminder_time.py` checks the time is real,
  snaps it to the nearest 30-minute step (halfway rounds up), and rejects it if it is outside that part of
  the day (for example 3:00 AM for a morning dose). A rejected or missing time leaves the dropdown
  unchanged and tells the patient to pick from the list. **The patient confirms the time by saving**; the
  existing plan validation checks it again then (ADR-0042).
- **The route proposes and saves nothing.** `POST /patients/{id}/reminder-time` is owner-only like the plan
  itself, caps the sentence at 200 characters, and counts its call in the usage table as
  `reminder_time` (ADR-0055). If the model is unavailable it answers "no time found", and the dropdown
  still works.
- **A new prompt**, `reminder_time_system_prompt_v1.txt`, treats the patient's words as information and not
  as instructions, returns a time only when one is stated or clearly fixed ("I wake up at 6 and take them
  right away"), and returns nothing for "after breakfast", a symptom, or two different times.

## Why this does not break the rule

The model does not compute a schedule, a dose or a date. It translates a time the patient said into
digits. Code bounds it to the part of the day and the dropdown's steps, and the patient has to press
Save. If the model is removed, nothing else changes. The calendar file and the schedule are still built
from the saved times by code.

## Alternatives considered

- **Model writes the question and picks the groups.** Rejected: more cost on every page load, and a risk of
  a wrong medicine name or advice-like wording, for no gain over fixed wording.
- **A model suggests default times.** Rejected: it would be choosing the time. Defaults stay the code's
  everyday times (8 AM, 1 PM, 6 PM, 9 PM).
- **Dropdown only.** Simplest and fully code-built. The sentence box was added because some patients find
  a sentence easier than scrolling for a time.

## Consequences

- **Limits.** The dropdown has 30-minute steps, so "7:15" becomes 7:30 and "7:10" becomes 7:00. A patient
  who wants 7:10 exactly cannot choose it. Times outside a part of the day's window are refused (a morning
  dose at 3 AM). A sentence with two times, or no time ("after breakfast"), gives nothing.
- **A symptom typed into the box** gets no time and the generic "pick from the list" reply. The box does
  not triage. The helper text under it says to call 911 for an emergency, and the Ask page still runs the
  safety gate.
- **Privacy.** The patient's typed sentence goes to the model service, like their questions in Ask do. It
  is not stored, and the usage row holds no text (ADR-0055).
- **Cost.** About $0.0001 per sentence with the fast model. A test of 12 sentences on the real model cost
  about $0.001 and read all 12 as expected (see `prompts/PROMPT_LOG.md`).
- **No limit yet** on how often the box can be used. That belongs with the request limits (group C).
- The schedule, calendar, safety gate, validators and extraction are unchanged.
