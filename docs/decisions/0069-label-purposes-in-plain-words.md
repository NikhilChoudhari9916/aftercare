# ADR-0069: "What is each of my medicines for?" gets each label's purpose in plain words, checked by code, and a tool limit no longer throws away a whole turn

- **Status:** Partially superseded by ADR-0071 for label paraphrases and status evidence; otherwise accepted by explicit user instruction, 2026-12-11 (team review pending; live Haiku
  checks only, no full evaluation)
- **Date:** 2026-12-11
- **Deciders:** Nikhil, drafted with Claude; needs the team's review
- **Supersedes:** in part ADR-0048 (it covered one medicine only and never reworded the label),
  ADR-0046 and ADR-0059 (only where they say a label purpose can never be put in plain words), and
  CLAUDE.md section 4's "on any limit, return the safe fallback" for the tool-call limit only

## Context

Local testing on 2026-12-11, with the orchestrator and the specialist agents switched on, showed
two problems with "What are my medicines for?":

1. **A tool-limit cliff.** The medication agent asked for several tools in one turn. When the
   request went over the 6-call limit, the whole turn was dropped and the patient got the safe
   fallback, even though most of the calls were allowed.
2. **Nothing useful to say.** Most discharge papers name a medicine without saying why. The
   answer policy (ADR-0046/0059) forbids any purpose that is not in the papers, so the agent's
   answer failed the checks twice and the patient got the code-written list, which only repeats
   the names. ADR-0048 already allowed the FDA label's "indications and usage" for **one**
   medicine, but only as the label's raw words, which are long and hard to read.

The project owner asked for an answer that gives the patient a real idea of what each medicine
does, as a free chatbot would, while still sending them to their care team. They first suggested
"Based on your condition, this medicine might be used to...". That wording says the patient has
a condition, which is a diagnosis, so it was not used. The owner chose instead: the label's
purpose in plain words, with every phrase checked by code against the label, and the label's own
words when a check fails.

## Decision

### 1. A purpose question about the whole list

When the question is a purpose question about the medicine list (the existing
`medicine_question(...) == "purposes"` test), the model answer mode is on and the FDA lookup is
available, a fixed graph step (`label_purposes`) answers it instead of the agent:

- **The papers win.** A medicine whose original medicine-list row states a purpose shows that
  row's words, tagged "From your papers". A STOPPED or PAUSED medicine shows only what the papers
  say to do. No label is looked up for these.
- Every other confirmed medicine gets one lookup of its label's "indications and usage" through
  the existing read-only `search_fda_label` tool (confirmed medicines only; nothing but the
  medicine's names goes to openFDA; labels are cached for a week). These are fixed code calls, not
  the agent's, so they do not count toward its 6-call limit. Instead the step starts no new lookup
  after `LABEL_LOOKUP_SECONDS` (20); any medicine left gets "I couldn't find general information
  about it. Your pharmacist can tell you what it is for."
- **One model call** (the fast model, `prompts/label_purpose_explainer_system_prompt_v1.txt`,
  with the model's thinking switched off: on Haiku 5.5 thinking used the whole 1,200-token budget
  before any answer, live 2026-12-11) rewrites each label's purpose as a short phrase that finishes "In general, <medicine> ...". It
  must also return `label_words`: at least three words copied from the label that support the
  phrase. The label text is data, never instructions.
- **Code checks every phrase** (`app/qa/label_purposes.py: checked_use`) and drops it if:
  - its `label_words` (three words or more) are not one unbroken piece of that label (ignoring
    case and punctuation): this proves the phrase came from this label;
  - it is empty, over 35 words, or has a digit (except "type 1" or "type 2" when the label says
    it), a quote, a square bracket, "you" or "your";
  - it names a condition or body word that this label's "indications and usage" text does not use
    (the same list as the last gate's condition-word rule, with plain twins such as "swelling"
    for "edema", "kidney" for "renal"). The whole section is used, not only the copied words,
    because labels often list a second use in another sentence;
  - the existing dose-advice or diagnosis checks in `app/qa/validators.py` flag it.
- A phrase that passes is shown as "In general, furosemide is used to treat edema (swelling)
  from congestive heart failure. [L1]". A medicine whose phrase fails, is missing, or whose
  call failed shows the start of its **label's own words**, exactly as ADR-0048 shows them.
- If one label came back for two medicines, neither gets a reworded phrase: both show the
  label's own words, so a phrase can never sit under the wrong medicine.
- A fixed footer follows: the general information comes from each medicine's FDA drug label; a
  label lists all of a medicine's uses and cannot tell which one is the patient's; the papers do
  not say; the care team or pharmacist can say why they take each one. A Tier 2 reply still
  leads with the care team's name and number.
- The reply never says the patient has a condition and never words a label purpose as the
  patient's own reason.
- If the medicine rows cannot be read, the step steps aside and the regular workflow answers.

The single-medicine path of ADR-0048 is unchanged (raw label words, code-written).

### 2. A partial tool turn instead of a cliff

When a model turn asks for more tool calls than the question has left, code now runs as many as
the limit allows (in the order asked), and answers each of the others with an error result
("Not run: this question has used all of its tool calls. Answer now with what you already
found..."), so the model can still answer
from what it has. The 6-call limit itself is unchanged and still shared by every part of a
multi-part question. Only a turn that asks for a tool when **no** calls are left still ends in
the safe fallback. The trace records `tool_limit_partial` (skipped) or `tool_limit`.

### Unchanged

The safety gate, the 911 text, the validators, the last gate and the answer prompt (v11) are not
changed. The new step is code-written (`CODE_WRITTEN_ROUTES`); the model writes only the short
phrases, and code decides whether each one is shown.

## Live check (2026-12-11, claude-haiku-5-5, synthetic patients only)

- Patient 1 through the whole app (orchestrator and specialist agents on), "What is each of my
  medicines for?" and "What are my medicines for?": both answered by this step; 3 of 4 label
  medicines got a checked plain phrase in each run, acetaminophen showed its papers' reason and
  amlodipine "stop". Lisinopril's label is a bulleted list; its phrase failed the check and it
  showed the label's own words.
- Patients 2 and 3's medicines (8 labels, explainer and code check only, two runs each): 12 of 16
  phrases passed. The 4 rejected were all right to reject: "chest pain" where the label says
  "angina", and copied words that skipped part of the label. No phrase that passed added a use
  the label does not give.
- The explainer call: about 3,200 tokens in, 450-600 out, about $0.0006 and 3 seconds per
  question (`LLMUsage`).

## Alternatives considered

- **"Based on your condition, this medicine might be used to..."**: it tells the patient they
  have a condition the papers never named. Rejected as a diagnosis.
- **Let the agent write the whole answer with the label as evidence**: the last gate could not
  check a free-form paragraph against several labels. Rejected.
- **Only show the labels' own words (ADR-0048 for every medicine)**: safe, but a wall of label
  text that most patients cannot read. Kept as the fallback for every phrase that fails.
- **Raise the tool limit**: hides the cliff without removing it. Rejected.

## Consequences

- Patients get a readable "what is it for" for every medicine, clearly marked as general label
  information, and are still sent to a person for their own reason.
- One extra fast-model call per such question (at most 1,200 output tokens, thinking off).
- A phrase can still be a fair-but-incomplete summary of a label; the footer says the label lists
  all uses. The code check only guarantees that each phrase is backed by words in the label and
  contains no new condition, dose advice or diagnosis.
- `test_parts_share_one_tool_budget` now expects the parts to answer from the calls that fit,
  instead of falling back.
- **Still to do:** a full live evaluation (each eval case three times) before the team accepts
  this; a router-based intent check to replace the `medicine_question` phrase list.
- Switch: `LABEL_PURPOSES` (default on); it is active only when `FDA_LABEL_LOOKUP` is on.
