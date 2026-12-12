# My metrics and repeatable local report

I combine operational records, evaluation results and participant feedback in one report. I keep
their periods and sample sizes separate. The command reads existing evidence; it does not start
the application, call a model, repeat participant sessions or change application records.

## My definitions

| Measure | Calculation and unit | Comparison period and source |
|---|---|---|
| Action-category match | Matched expected/observed categories divided by completed scored cases. | One specified benchmark run and settings. Revision 19 comes from the saved core JSON; the semantic-reading comparison is a separate PR #95 author-reported snapshot. |
| Required keyword coverage | Found required regex groups divided by required groups. | Same test set within its recorded run. Keyword coverage is not factual support or clinical accuracy. |
| Exact emergency response | Expected emergency cases receiving the exact fixed reply divided by expected emergency cases. | The named benchmark run. This does not establish recall for all possible emergencies. |
| Model-judge support | Claims marked SUPPORTED divided by claims actually reviewed. | The three recorded judge samples in revision 19. I report both the nine claims and the three answers. The judge can be wrong. |
| Question interpretation | Fully correct readings divided by reading attempts, with the prompt and repeat count. | The old phrase list used 61 messages once; the new reading tests used 76 messages twice. I show these samples separately and do not compute a matched improvement from them. |
| Task completion | Explicitly completed subtasks divided by sessions with observations for that subtask. | Original sessions for Users 5-7. Users 1/2 supplied feedback only and are excluded from task denominators. Calendar download is a subtask, not proof of correct medicine timing or an entire successful journey. |
| Ease of use | Sum of recorded numeric ratings divided by number of numeric ratings, on the original 1-5 scale. | The original feedback round. Only two numeric ratings exist. I do not assign a number to positive wording or treat missing ratings as zero. |
| Latency | Nearest-rank p50/p95 of completed requests, in milliseconds. | Optional database window [start, end), grouped by workflow. Busy refusals are excluded; Ask's answered cohort also has a separate latency result. These operational outcomes still do not prove correctness. |
| Answered-outcome rate | Ask requests with outcome answered divided by completed Ask requests. | Optional database window. It is an operational outcome, not task success. |
| Final fallback and fallback-path rates | Final fallback outcomes, or unique requests that reached a fallback step, divided by completed Ask requests. | Optional database window. The path metric recognises part-prefixed steps. A verified excerpt or partially answered split reply can have a fallback path without a final fallback outcome. |
| Retry rate | Unique Ask requests with at least one retry step divided by completed Ask requests. | Optional database window. Several retries/parts in one request count once. |
| Busy and service-error rates | Busy requests, or nonbusy HTTP 5xx requests, divided by completed requests in the workflow. | Optional database window. Busy 503 replies are separate from other server failures; expected 401/403 denials are not 5xx errors. |
| Observed throughput | Completed requests divided by seconds in the observation window. | Optional database window, including busy replies. This is observed traffic, not demonstrated maximum capacity. The recorded load-test rows are separate local scripted-model trials. |
| Model usage | Sum of recorded calls and input/output tokens. Stored priced estimates cover only calls with a recorded price. | Usage rows whose call timestamp is in the optional database window. These include extraction and other workflows; I do not divide their total by Ask count. Missing prices remain unpriced. |

## What is in the saved report

- The saved revision-19 core run, including its small claim-support evaluation.
- ADR-0069's focused checks for main `f97bd06`, without calling them a full evaluation.
- The immutable PR #95 candidate snapshot `147df44`, compared with `85cf792`. It was open when
  captured. Its reported results remain distinct from merged-main measurements. I include the
  multi-part fact counts as well as the improved reading and fallback counts.
- Gopal's existing local scripted-model load-test rows, separately for each injected model delay
  and concurrency level. The 16-request latency mixes fast busy responses with answers. I do not
  average the row percentiles or present these as hosted-model measurements.
- Five feedback records, three fuller task records and two numeric ratings. The original
  sessions list 86 model calls across upload, Ask and reporting. Token totals are not recorded in
  those session notes. No post-fix participant scores are inferred from implemented fixes.

`metrics-inputs.json` holds the selected documented observations and their source locations.
The load rows and participant observations were checked against the original records. SHA-256
fingerprints detect changed local source documents before the report is generated. They do not
prove the correctness of an interpretation or verify the candidate's unavailable raw outputs.
If a source changes, I review its observations before updating the input snapshot.

## How I run it

From this checkout, with the project environment active:

```bash
python -m scripts.metrics_report
python -m scripts.metrics_report --json
```

The first command prints the readable report; the second prints the same measures as JSON.
I can save either output with normal shell redirection. The recorded-only output is repeatable
and requires no database, credentials or network connection.

To add real local telemetry from an existing database:

```bash
python -m scripts.metrics_report --database /path/to/aftercare.db --hours 24
python -m scripts.metrics_report --database /path/to/aftercare.db --hours 24 --json
```

I can add `--until` with an ISO-8601 time including its UTC offset for a fixed end boundary.
The database opens with SQLite read-only mode and query-only protection, inside one read
transaction. A missing database or missing metrics tables produces an error, not a new empty
database. The report does not initialise tables or change journal mode.

The database section names its exact UTC interval. Request cohorts use request-start time;
their steps stay attached to those requests. Usage rows use call time, so the two token views
can differ at a boundary and must not be added together. An unknown database release is not
automatically assigned the code checkout's release. I need a known single-release window for
release-to-release comparisons; the current tables do not record release versions per row.

## How I read the results

Empty or incomplete observations stay unmeasured, not healthy. Incomplete request traces are
excluded and counted. An all-busy window has no answer latency. Missing quality or participant
observations are never filled from operational outcomes. The report does not automatically
apply the proposed thresholds in my separate
[health-signals plan](https://github.com/NikhilChoudhari9916/aftercare/blob/6b42757779cd6cd9c437fd375b0238ad0c53eb60/docs/assignment6/health-signals.md).

Routine output includes aggregate measures and source references. It excludes patient/request
IDs, questions, answers, paper passages, participant identities and free-text errors. Only an
authorised operator should read a database export. I retain the project's existing privacy and
retention rules. Real output quality still requires review against the original evidence.

## Checks

I test the recorded totals, denominators, missing ratings and source-change handling. I also
test the read-only database path, window boundaries, nested retry/fallback steps, empty/all-busy
windows, incomplete traces and unpriced usage. Temporary synthetic telemetry exercises the
database option; it is not presented as a new app evaluation or participant result.
