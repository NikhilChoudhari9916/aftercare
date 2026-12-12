# My system-health and degradation checks

I use this plan to decide when AfterCare needs investigation and who should respond.
The thresholds below are proposed starting points for the course deployment. They are not
measured service guarantees or running alerts. I will compare them with deployment observations
before adopting them with the team. The participant-feedback fixes are already part of main.

## What I can measure now

The existing request and step traces record workflow outcomes, latency, retries, errors and
model-token counts. `python -m app.trace_report --since-hours 24` gives an operational summary.
`python -m app.usage_report` gives recorded model usage and estimated charges. Neither report
proves that a clinical answer was correct or that someone completed a task.

I measure answer support and completeness from reviewed synthetic test answers. I measure task
success from an explicit task checklist, and satisfaction from the feedback already collected
or new voluntary responses. I keep these sample sizes separate from request counts. A model
judge's verdict is an evaluation signal, not proof of clinical correctness.

## Windows, baselines and missing data

- I propose two consecutive, non-overlapping 15-minute windows for operational warnings and
  a daily review of quality, usage and feedback. I record the observation window with each report.
- I compare the same workflow and outcome category at a similar load. I keep the release,
  model/prompt versions and orchestrator settings with the baseline. Local scripted load-test
  timings do not establish a hosted-model latency baseline.
- I use completed requests only for request rates. I exclude busy refusals from answer latency
  and report them separately. I separate fast emergency replies from normal answer latency.
- I show the numerator, denominator and sample size. Empty data means **not measured**, not zero
  failures or a healthy system. An all-busy window has no measured answer latency. The existing
  trace report includes busy latency when no nonbusy request exists, so I must check that case
  before interpreting its p50/p95.
- I use the minimum sample sizes below for rate-based warnings. Below that size I inspect the
  available cases and mark the trend as insufficient data. Confirmed safety or access incidents
  never wait for a minimum sample or a second window.

## My proposed signals and first response

| Signal | Calculation or observation | When I investigate | Proposed first owner and action |
|---|---|---|---|
| Availability | External reachability/health checks plus a separate synthetic sign-in and core-workflow check. `/health` is not in request traces. | Three consecutive failed checks at one-minute intervals. Any failed critical journey also needs inspection. | Nikhil checks hosting, sign-in, database/storage and provider configuration. A health response alone does not establish workflow readiness. |
| Slow answers | p95 of completed, nonbusy answers in the same workflow/outcome cohort. | Above 1.5 times the measured deployment baseline in both windows, with at least 30 observations in each. If the baseline is missing, establish it first. | Gopal inspects step timings, retrieval, tools and model calls. Nikhil checks host capacity and provider responses. |
| Service errors | Nonbusy HTTP 5xx requests / all completed requests. Busy 503 responses have their own signal. | At least 5% in both windows, with at least 30 requests in each. Three consecutive nonbusy 5xx responses trigger immediate investigation even at low traffic. | Nikhil checks the failed service; Gopal investigates workflow/tool failures using the request trace. |
| Capacity pressure | Ask requests marked `busy` / all completed Ask requests. | At least 10% in both windows, with at least 30 Ask requests in each. | Gopal checks admission limits and in-flight work with Nikhil. Increasing the limit needs a load test. The limit is per backend process, not a shared deployment quota. |
| More retries or fallback paths | Unique Ask requests with any `retry` or `fallback` step, including `part1:retry` and `part2:fallback`, / completed Ask requests. | Either rate rises by at least 10 percentage points above the matched baseline in both windows, with at least 30 Ask requests in each. | Rekha identifies affected synthetic cases; Gopal checks routing, retrieval, checks and merging. I count a request once even when several parts retry. |
| Quality or task regression | Supported/complete answers / reviewed answers, and completed tasks / attempted tasks, per use case and method. | A drop of at least 10 percentage points against the fixed test baseline, with at least 10 observations in each compared sample. I inspect any newly failing fixed case even with fewer observations. | Rekha reproduces and records the failure, then assigns the affected component for a reviewed fix and retest. |
| Unexpected model usage | Recorded model calls and input/output tokens per comparable completed nonbusy Ask request, from its model steps. | Either average rises above 1.25 times the matched baseline in both windows, with at least 30 comparable requests in each. | Rekha checks request mix and retry/part counts with Gopal. Nikhil checks provider usage. A model call without a recorded price stays unpriced. |
| Usability decline | Mean voluntary rating on a consistent 1-5 scale, together with task-linked feedback. | Mean falls by at least one point against the previous comparable sample, with at least five ratings in each. A reproducible blocked core task needs investigation immediately. | Rekha reviews the existing or new evidence and retests the affected task. I do not invent ratings or count technical tests as participants. |
| Safety or access failure | A confirmed unsupported patient-specific claim, prohibited treatment instruction, missed expected emergency response or cross-patient disclosure. | Any confirmed occurrence. I triage a suspected occurrence immediately and check the evidence. | All three respond: Rekha preserves a minimal synthetic reproduction, Gopal checks the pipeline, and Nikhil restricts the affected feature or rolls back as appropriate. Fixed emergency handling remains in force. |

## How I interpret outcomes

I call `outcome=answered` an **answered-outcome rate**, not accuracy or task success. A merged
answer can be marked answered while another part falls back. A verified original excerpt can
also be marked answered. The existing trace report's final-fallback rate does not capture all
of these paths, so I inspect fallback steps and the actual synthetic evaluation output as well.

I report HTTP errors separately from workflow fallbacks, because a fallback can return HTTP 200.
I do not count an expected permission denial as a server failure. Token use from trace steps is
request-scoped; the usage table also includes extraction and other calls, so I do not divide
its total by the number of Ask requests and call that an Ask cost. Missing traces, incomplete
token recording or deleted records limit the observed sample and must be stated.

## My response and recovery process

1. I identify the affected workflow, release/settings and observation window. I inspect the
   aggregate report and authorised internal traces without putting patient text in shared reports.
2. I separate capacity pressure, model/provider failure, a workflow bug and a quality regression.
   I reproduce the issue using synthetic data and agree on the smallest fix with its owner.
3. For a confirmed safety/access incident, we restrict the affected capability promptly. For an
   operational warning, we investigate before changing limits or enabling optional agents.
4. The owner adds an appropriate regression check. Another teammate reviews the change and
   the relevant safety/access tests before release. We keep the last known working release ready.
5. I repeat the failed scenario and compare the same measures after deployment. I record the
   outcome and continue monitoring; a quieter or empty window alone does not prove recovery.

## Worked examples of the decisions

These are illustrative calculations, not results from the deployed application.

| Example input | Decision under this plan |
|---|---|
| Baseline p95 4 seconds; two windows each have 40 comparable answers at p95 6 seconds. | The latency rule does not trigger: it requires more than 6 seconds. Review other signals independently. |
| Baseline p95 4 seconds; two windows each have 40 comparable answers at p95 7 seconds. | Investigate slow answers: both exceed 1.5 times baseline and meet the sample rule. |
| 20 of 40 Ask requests are busy and the other 20 are answered. | Busy rate is 50%. Answer latency uses only eligible answers; the capacity signal needs a second qualifying window. |
| 30 of 40 requests end as answered, but four of those used a fallback path. | Answered-outcome rate is 75%; the fallback-path count includes those four. Accuracy still needs reviewed answer evidence. |
| No requests or no feedback ratings. | Not measured. Do not mark performance, quality or satisfaction as passing. |
| One confirmed cross-patient disclosure. | Immediate incident response, regardless of request volume. |

## Handoffs

I can define these checks locally. Nikhil supplies the deployed entry point, configuration and
access to a privacy-safe metrics export before I collect hosted observations. Gopal confirms
the trace interpretation and intended orchestrator settings. I will use the tested settings;
this plan does not enable the optional orchestrator or change any safety rule.

Sources: Assignment 6 requirements and the existing [trace fields](trace-fields.md),
[reliability report](reliability-report.md), [orchestrator evaluation](orchestrator-eval.md),
[`app/trace_report.py`](../../app/trace_report.py) and
[`app/usage_report.py`](../../app/usage_report.py).
