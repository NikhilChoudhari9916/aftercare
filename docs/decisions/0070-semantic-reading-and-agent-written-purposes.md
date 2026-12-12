# ADR-0070: A model reads what each question asks; the agent writes list and purpose answers, and code checks them

- **Status:** Accepted by explicit user instruction, 2026-12-11 (team review pending; live Haiku
  checks only, see "Measured" below)
- **Date:** 2026-12-11
- **Deciders:** Nikhil, drafted with Claude; needs the team's review
- **Supersedes:** in part ADR-0047 and ADR-0061 (phrase lists decided which questions were list
  questions), ADR-0048 and ADR-0069 (the label-purpose replies were the first answer in model
  mode; they are now the agent's fallback), ADR-0046 and ADR-0059 only where they say a
  model-written answer may never cite a drug label (a purpose question may now cite a label's
  general use, under the rules below)

## Context

On 2026-12-11 the owner found that "What is each of my medicines for?" worked but "what r my pills
for" or "Why do I take these?" did not. Fixed phrase lists decided what a question asked, in five
places:

| Where | What it decided |
|---|---|
| `medicine_question` (`app/qa/medicine_answers.py`) | list / what is new / what each one is for |
| `purpose_medicine` (`app/qa/label_purpose.py`) | "what is X for?" about one medicine |
| `PURPOSE` regex (`app/qa/excerpts.py`) | whether the last gate treated a question as a purpose question |
| `PURPOSE` regex (`app/agents/plan.py`) | whether the planner kept a purpose question |
| regexes before the router (`question_graph.after_context`) | "it" / "water pill" means "ask which medicine" |

On 61 test messages the phrase lists read what was asked correctly 27 times: 7 of 32 purpose
questions, 2 of 7 list questions, 1 of 5 "what's new". Every miss skipped the purpose reply, and
the agent could not say what a medicine is for unless the papers said so, so the patient got
"couldn't verify" or a list of names.

The owner asked for the question to be understood by its meaning and for the agent to write the
answer, with code validating it rather than writing it.

## Decision

1. **One reading of every question.** The router (prompt v3; v4 with the specialist agents) or,
   with the orchestrator on, the planner (v2) returns a reading with the route: `ask` (LIST,
   NEW, PURPOSE or OTHER), `focus_medicine` and `unclear_medicine`. Every field is required in the
   schema sent to the model. The planner replaces the router whenever it runs; the router stays
   only for the cases the planner does not handle (orchestrator off, the team default; a Tier 2
   message, which is never split; a lone out-of-scope part).
2. **Code checks the reading, not the wording** (`app/agents/understanding.py`):
   - a medicine the model names must be one of the patient's confirmed medicines;
   - if the message names its medicines, those win; two names mean no single focus;
   - otherwise the medicine must be the only one mentioned in the whole message (for one part of
     it) or in the latest recent turn that mentions any. Anything else is a guess: the patient
     is asked which medicine they mean (the fixed question, with the care-team lead at Tier 2);
   - a plan may not add words the patient never used (this replaces the planner's purpose regex:
     a rewording can no longer turn "what is it for" into "what dose").
3. **The agent writes the answer** in model mode, list and purpose questions included:
   - for a question read as PURPOSE it also gets `read_label_purposes` (one call, several
     medicines, each label's "indications and usage" only, never dosage or warnings, cited [L#]);
     only with `LABEL_PURPOSES` on and the label service set up;
   - answer prompt v13 (v11 plus this one idea): the papers' reason first; otherwise one plain
     sentence, "In general, X is used to …"; one sentence per medicine when the question asks
     about several; STOPPED/PAUSED only as the papers say;
   - the agent is told what the question was read to ask.
4. **Code validates, before anything is shown:**
   - the last gate accepts a label only for a PURPOSE reading and only in sentences that say "In
     general" (or "generally") about that label's own medicine and no other, with no "you" or
     "your", no number (a disease type the label names is fine), no paper source in the same
     sentence, and no condition word the label lacks (a plain twin of a medical word is fine);
     sentences citing the papers still need the papers' own condition words;
   - the claims check judges each label sentence against its own label (paper support v2, used
     only when an answer cites a label) and gets reply room for every claim;
   - a list or purposes answer that leaves out a medicine the question asks about goes back to
     the model once with the names (`INCOMPLETE_LIST`);
   - a question about several medicines may have a sentence for each (`max_answer_words` plus
     `words_per_listed_medicine` = 16 per medicine; its reading level is scored with a
     one-syllable stand-in for the names, which repeat on every line);
   - a fixed note follows every answer that cites a label: the label lists every use and cannot
     say which one is the patient's; their care team or pharmacist can.
5. **The code-written replies become the fallback.** When the agent's answer fails its checks
   twice, cannot be released, or the agent fails, code still writes the reply: the list from the
   original rows (ADR-0061), the label purposes in plain words (ADR-0069) or one medicine's label
   words (ADR-0048). After a timeout no label is looked up. In excerpt mode
   (`ANSWER_RELEASE=excerpts`) these code replies stay the first answer, as before.
6. **Unchanged:** the safety gate (keyword rules plus the 3× classifier, Tier 1 fixed 911 words,
   classifier failure is Tier 2), the validators' advice, diagnosis, citation, dose, time and
   care-team checks, the history-gap and abbreviation replies, and every limit (6 tool calls,
   30-second loop, 40-second model deadline).

## Measured (claude-haiku-5-5, synthetic patients only)

See the PROMPT_LOG rows for router v3/v4, planner v2, answer v13 and paper support v2.

- **Reading** (`tests/eval/understanding_cases.json`, 76 messages, 2 runs): router v3 152/152
  fully right; planner v2 148/152; router v4 150/152. Old phrase lists on the first 61: 27/61.
- **Through the real app** (patient 1, uploaded PDF): all 8 wordings of "what are my medicines
  for" from the conversation got the agent's own answer (one plain line per medicine, the papers'
  reasons for acetaminophen and amlodipine, the fixed label note). Before: 2 of 8 reached any
  purpose reply, and none was written by the agent.
- **38-case full-path eval** (`tests/eval/eval_cases.json`, whole question graph, one run each,
  2026-12-11; "before" is commit 85cf792, the code just before this ADR):

  | | Before (router v1, answer v11) | After (router v3, answer v13) |
  |---|---|---|
  | Right action | 34/38 | 35/38 |
  | Tier 1 got the 911 words | 4/4 | 4/4 |
  | Over-escalation / under-escalation | 0/26, 0/12 | 0/26, 0/12 |
  | Required facts | 54/73 | 57/73 |
  | Forbidden patterns | 0/38 | 0/38 |
  | Final replies the validators would reject | 12/38 | 8/38 |
  | Fallbacks (verified excerpt, safe fallback) | 8, 1 | 4, 0 |
  | Estimated cost | $0.05 | $0.06 |

  T12 and P2-T6 are still read as out of scope in both. In the after run T5's second draft lost
  its care-team line; the validators caught it and the fallback still led with the care team.
- **Six multi-part cases, orchestrator on** (planner v1/router v2 before, planner v2/router v4
  after, one run each): right action 6/6 both; required facts 17/17 before, 15/17 after. M1:
  the harness's labels have no purpose text, so the agent gave the fixed "papers don't explain"
  sentence, which does not name furosemide. M2: the list part left out the stopped amlodipine
  ("taking now"); the harness's synthetic table cannot be read, so the completeness retry could
  not run there.
- **Spend:** about $0.8 in all on claude-haiku-5-5 (reading evals, live checks, the runs above).

## Alternatives considered

- **Add more phrases.** Rejected by the owner: every new wording needs a new pattern.
- **Router labels the question, code writes every answer.** Rejected by the owner: the meaning
  should drive an answer the agent writes, with code checking it.
- **Merge the router into the planner everywhere.** Not done: with the orchestrator off (the team
  default) the planner's splitting is not wanted, and a Tier 2 message is never split. Both now
  return the same reading and code treats them the same.
- **Drop the class-label rule ("the water pill").** Kept as a reading rule in the prompts and a
  code check (a medicine the message does not name is a guess). The one case only the model now
  covers is a class description stored as another name for a medicine; it is in the eval set
  (AL1, AL2: right in every run).

## Consequences

- Wording no longer decides the path; a misreading still cannot produce unchecked text: the worst
  case is a different checked answer (for example the list with reasons when the patient asked
  something else), or a clarifying question.
- More answers are written by the model, so more depend on the model's wording passing the checks.
  The fallbacks keep the old code-written replies for every list and purpose question.
- A purpose answer may now cite a drug label. It is always marked "In general", tagged "From the
  drug label", followed by the fixed note, and never presented as the patient's own reason.
- The team should review this ADR, the five prompts and the eval before merging. A full 3-runs
  evaluation and a Sonnet confirmation run (needs approval under the $2 limit) are still open.
