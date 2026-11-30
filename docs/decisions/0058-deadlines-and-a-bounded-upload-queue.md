# ADR-0058: One deadline for a question's model calls, one for a drug-label lookup, and a bounded upload line

- **Status:** Accepted by the project owner's request, 2026-11-30. Teammate review is still needed.
- **Date:** 2026-11-30
- **Deciders:** Nikhil (project owner)
- **Supersedes:** none. It is the second step of group C in `docs/backend-scope.md` (security review F6),
  the parts that need no policy numbers. Spending caps and per-person request limits are not here.

## Context

Three things could make the app hang for everyone, even with one user:

1. **A question's 30-second limit was only checked between agent steps.** One model call that hung could
   keep the patient waiting for the whole 60-second call limit, and the model library retried it up to
   twice, so the worst case was several minutes.
2. **A drug-label lookup had no limit for the whole of it.** It tries each name and two fields, each
   request waiting up to 5 seconds, so one lookup could take 20 seconds or more.
3. **The upload line was unbounded.** Two workers read uploads (about 15 seconds each), and any number of
   uploads could wait behind them.

## Decision

- **A question has one deadline for every model call** (`app/deadline.py`, `DeadlineLLM`). The ask route
  works out the end moment at the start of the request, and each call is given only the time that is left
  as its own time limit, with **one attempt and no retries** (`timeout_s` on the model wrapper in
  `app/llm.py`). Once the moment has passed, no new call starts: it raises the same "model unavailable"
  error as any other model failure, so each part already has its safe answer. The safety check treats it as
  Tier 2, the router sends the question to the answering agent, the agent gives the safe fallback, and the
  support check fails closed. The deadline is `question_deadline_seconds`, **40 seconds**: the safety
  check's 10 plus the agent's 30. A keyword emergency makes no model call, so it still gets the fixed 911
  words (tested with a deadline of zero).
- **A drug-label lookup has a limit for the whole** (`external_total_seconds`, **10 seconds**, twice the
  per-request 5). Each request gets the smaller of its usual limit and the time left, and when none is
  left the lookup ends with the plain error it already used for "not reachable". It never makes a fourth
  request that could not finish.
- **The upload line is bounded** (`job_queue_limit`, **20 waiting** behind the two workers). When it is
  full the upload is refused with 503 and "AfterCare is busy reading other papers. Please try again in a
  few minutes.", **before anything is saved or read**. If another upload takes the last place between that
  check and the submit, the job is marked failed with the code `busy` and the same message. The index
  warm-up that follows confirming is only a head start, so a full line skips it quietly and the first
  question builds the index itself.

## Alternatives considered

- **Kill the question's worker thread at the deadline.** Python cannot stop a thread, and the thread would
  still hold the database session. Limiting each model call is the safe way.
- **A larger rewrite of the question graph with a timer node.** More code and no better result than
  limiting the calls that can hang.
- **Keep retries inside the deadline.** A retry that fits would sometimes rescue a question, but each retry
  spends the time that is left, and the safe fallback is already the answer on failure. Not now.

## Consequences

- **What the question deadline does not cover.** It limits model calls. Retrieval, the database and tools
  still take whatever they take, so a question can end a little after the deadline. The drug-label lookup
  has its own limit above.
- **No retry on a question's model calls.** A brief network blip that a retry would have hidden now gives
  the safe fallback. Uploads and the reminder box keep the usual retries.
- **A safety-check call that is still running when the check gives up** (the classifier waits 10 seconds)
  now ends by the deadline instead of the 60-second limit. It is still not cancelled sooner.
- The 20-place line is a generous ceiling, not a tuned figure. It stops unbounded growth; it is not a
  fairness rule between people (that is the per-person limit, still to be decided).
- The safety gate, the output validators, the agents' rules, the prompts and the extraction are unchanged.
