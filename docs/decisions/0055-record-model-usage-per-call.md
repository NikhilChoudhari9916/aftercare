# ADR-0055: Record what every model call used, with no text, before setting any limit

- **Status:** Accepted by the project owner's request, 2026-11-30. Teammate review is still needed.
- **Date:** 2026-11-30
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It is the first step of group C in `docs/backend-scope.md` (security review F6).

## Context

Every upload and every question calls the paid model, and nothing recorded what a call used.
The plain model call returned token counts that nobody stored, and the structured call (used by
extraction, the router and the support check) threw them away. So the project could not say
what a demo cost, could not enforce a spending limit, and could not choose sensible request
limits. One question makes about six model calls: three safety-classifier runs, the router, and
one to six answering steps, plus the support check.

## Decision

Measure first. Nothing is limited or blocked by this change.

- **A new table, `LLMUsage`**, one row per model call that got an answer: patient, user, purpose,
  model, input tokens, output tokens, an estimated cost, and the call's duration. **No question,
  answer, document or prompt text** (ADR-0031). It is a new table because `create_all` does not add
  columns to an existing one, so `QALog` and a developer's existing database are left alone.
- **Where it is recorded.** `app/llm.py` reports each call's counts through an optional `on_usage`
  callback on both `complete` and `extract`. A wrapper (`MeteredLLM`, `app/usage.py`) holds the
  patient and user, passes the callback, and writes the row in its own short database session.
  The upload and Ask routes wrap the model; no other call site changes. The patient and user are held
  in the wrapper, not in a global, because the safety classifier runs its three calls on separate
  threads.
- **Purpose** is worked out from the shape of the call: a structured call by the name of its
  schema (`ExtractionResult` is the upload, `Route` the router, `GroundingVerdict` the support
  check), a call with tools is the answering agent, and a plain call is the safety classifier.
  Anything else is "other", so it is still counted.
- **Cost** is an estimate from a price table in `app/config.py` (US dollars per million tokens,
  taken from Anthropic's published pricing on 2026-11-30): Sonnet 5.5 $2 in and $10 out, Haiku 5.5
  $0.10 and $0.50 (and $0.50 and $2.50 for a prompt over 100,000 tokens), Opus 5.5 $4 and $20. The
  token counts are the record. A model with no listed price is counted and its cost left empty.
- **A refused or cut-off call is still counted**, because it used tokens.
- **A recording problem never fails a call or slows an answer**: it is logged by type only and
  ignored. This matters most on the safety path.
- **Reading it:** `python -m app.usage_report` prints calls, tokens and estimated dollars by day,
  purpose and model, and a total.
- **Deleting a patient's data** deletes that patient's usage rows with it (they carry a
  `patient_id`). Nothing deletes a patient yet (group A), so no total is kept; when deletion is
  built, a running total can be kept without the patient link.

## Alternatives considered

- **Add token columns to `QALog`.** Rejected: it does not hold the upload or the classifier runs, and
  it would break an existing database.
- **Pass a `purpose` argument at every call site.** More explicit, but it edits the safety
  classifier. Inferring it from the call's shape touches no safety code.
- **A global "who is asking" variable.** Rejected: it would not reach the classifier's threads.
- **Limits in the same change.** Rejected: limits chosen without numbers are guesses.

## Consequences

- **Limits.** A call that fails before the model answers has no counts and is not recorded. A call
  retried inside the Anthropic library counts once. A structured reply that the library cannot
  read as the requested shape loses its counts, because the library raises before giving them.
  Prompt caching is not used, so its cost is not modelled. The purpose rule would call a new
  structured call "other" until the table in `app/usage.py` is updated.
- The price table must be checked when a price changes or a model is added.
- The safety classifier now makes one small database write after each of its three calls. A
  failure there is ignored and cannot change the tier. The safety code itself is unchanged.
- The extraction prompt, schema, safety gate and output validators are unchanged.
- Next steps, each its own decision: a spending cap, per-user request and upload limits, a
  concurrency cap and a hard deadline per question.
