# ADR-0078: A course's first day at home gives its last day

- **Status:** Accepted by the project owner's instruction, 2026-12-12 (team review pending)
- **Date:** 2026-12-12
- **Deciders:** Nikhil (owner), built with Claude
- **Supersedes:** in part ADR-0054 ("nothing is worked out from a length")

## Context

Papers often give a course as a length: "Prednisone 40 mg PO daily x 5 more days". ADR-0054
decided that code never turns a length into a last day, because the papers do not always say
where the count starts, and it asked the patient to type the last day. On the hosted demo the
owner found that hard: the patient has to count the days themselves. He asked for the app to ask
when the course starts and work out the last day.

## Decision

1. Code reads a course's length in days from the papers' own words (`course_days` in
   `app/summary/courses.py`): "x 5 more days" is 5, "for 2 weeks" is 14. It gives no length when
   the course already has a last day, or when the papers give two different lengths.
2. On the confirmation card for such a course, the patient is asked: "Your papers say this course
   lasts 5 days. When did you take (or will you take) your first dose at home?" Code works out the
   last day as first day + length − 1. It shows the result ("Your last dose would be Thursday,
   December 17, 2026") and puts it in the last-day box. The patient keeps it with "Looks right",
   or changes either box.
3. The start point is the patient's, never guessed, so ADR-0054's concern holds. The last day is
   their entry, used everywhere under ADR-0075 and noted in plain words beside the papers' words.

## Consequences

- No counting for the patient; one date to pick.
- Checked end to end in a local browser with the real backend and Haiku on synthetic Patient 4:
  Prednisone "x 5 more days" with a first day of December 13 was saved with the last day
  December 17, shown in plain words, and blocked nothing.
- The Schedule page's "Needs a last day" list still asks for a last day. Offering the first-day
  question there too is a follow-up.
