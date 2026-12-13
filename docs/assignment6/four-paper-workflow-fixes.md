# My four-paper workflow fixes

I reproduced the document-format and reminder issues using the original synthetic PDFs in
`data/synthetic`. I tested the local backend with fixed extraction fixtures, so these checks
exercise the application without asking a hosted model to produce new answers.

| Area | What I changed and checked |
| --- | --- |
| Medicine instructions | I added a separate reader for complete table, paragraph and bullet instructions. The review cards and Summary show the original instruction instead of reporting it as unverifiable just because a status marker is missing. |
| Strength and amount to take | I labelled the extracted strength as “Strength.” I kept tablet counts, ranges, daily limits and other conditions in the complete paper quotation, without calculating a new prescription. |
| Schedule and calendar | I included the complete instruction in visible reminders and detailed calendar descriptions. I checked carvedilol’s “with food,” acetaminophen’s tablet count and limit, and docusate’s “while taking oxycodone.” Private calendar descriptions remain generic. |
| Eight-hour reminders | I removed the uneven morning/midday/evening defaults. I checked that an evenly spaced plan is accepted and that an old uneven plan cannot continue exporting reminders. The overnight gap is checked too. |
| Patient 1 visits | I joined the wrapped table cells in column order, keeping `10:30 a.m.`, the “Bring” instruction and the complete phone number together. I retained the unchanged raw row as evidence. |
| Primary-care booking | I added the explicit clarification that the papers give no exact appointment date and say to call to schedule. I do not calculate an appointment date from a relative window. |
| Patient 2 Visit prep | I show its shared follow-up paragraph once rather than repeating it for all three extracted visits. Each visit still keeps its own plan. |
| Patient 4 Visit prep | I recognise complete follow-up bullet lines without requiring a final full stop. Nearby contacts and pending-result bullets are kept out of the visit quotations. |
| Conflicting appointment date | I flag the follow-up date that precedes discharge in Summary, Schedule and Visit prep. I leave it out of the calendar until a valid corrected booking is saved, and keep the paper conflict visible. |
| Appointment clock | I parse an explicit `@ 1400` as `14:00`. I checked ordinary a.m./p.m. times, invalid clocks and time windows as well. |
| Paper urgency wording | I keep the original urgent destination. An extracted emergency tier alone does not establish that the paper says “call 911.” The existing emergency safety handling stays in place. |
| Long instruction fallbacks | I select complete relevant instruction sentences when they have independent context. I retain conditions such as “unless his surgeon says so” and “only after day 5,” and retain the complete passage as evidence. |

## My checks

I checked that instructions cannot come from another patient's pages, that edited items do not
restore replaced paper details, and that an unknown medicine row cannot be absorbed into a
neighbour's instructions. I also checked that injected or unbounded text stays out of the
complete-instruction display.

I ran the final full offline suite: **2,818 tests passed**. Before that final run, I also ran
the focused backend and UI checks: **715 tests passed**. Those focused tests are included in
the full suite; I do not add the counts together.

I checked lint, formatting and whitespace. All passed. The test run reported seven existing
dependency deprecation warnings and no test failures.

I can repeat the offline suite with:

```sh
APP_ENV=test ANTHROPIC_API_KEY='' PYTHONDONTWRITEBYTECODE=1 \
python -m pytest -q -m 'not eval' -p no:cacheprovider
```

## Hosted recheck

These are local fixes. The deployed application still needs a walkthrough after the changes
are reviewed and deployed. I have not established a cause for the earlier intermittent Ask
fallbacks or server 502 response, so I do not count those as resolved by these display fixes.
