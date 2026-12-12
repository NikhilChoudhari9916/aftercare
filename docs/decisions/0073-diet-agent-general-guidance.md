# ADR-0073: A diet agent under the orchestrator answers "what should I eat?" from the papers, sourced general guidance and this patient's cautions

- **Status:** Accepted by the owner's instruction, 2026-12-12: switched on by default, with a
  "Dietary choices" section on Recommendations. Clinician review of the guidance list still pending
- **Date:** 2026-12-12
- **Deciders:** Nikhil (user-directed), built with Claude; Vinaya and Tirth to review
- **Supersedes:** this ADR's own first version (a code-built list that a model only reworded)

## Context

The owner asked for a diet agent that tells the patient what to include in their diet, even when
the discharge papers say nothing about it. ADR-0025 planned such an agent and required its own
ADR first, covering its sources, its extra safety rules (food and medicine interactions, the
papers' limits) and tests.

The first version of this ADR was not an agent: code built the whole list from rules, and a fast
model only reworded one reason per item. The owner rejected that ("why call it an agent if it's
not agentic"), for the same reason ADR-0070 replaced phrase lists in Ask: the model must reason
about the question, and code should only check and fall back. ADR-0074 also made the specialist
agents and the orchestrator the default. Every new feature is built around them.

The risk is real: general advice can clash with a patient's own situation, for example
potassium-rich foods with potassium chloride and lisinopril (patient 1), leafy greens with
warfarin, water with a fluid limit, or nuts with a nut allergy.

## Decision

1. **A specialist agent under the orchestrator.**
   - Router prompt v5 and planner prompt v3 add a **DIET** route: what to eat or drink, foods to
     include, meal ideas, or whether a food fits the patient's medicines or limits. A question
     only about what the papers say about food stays SUMMARY.
   - The planner can split "what should I eat, and when is my follow-up?" into a DIET part and a
     SUMMARY part.
   - A Tier 2 message never goes to the diet agent, and Tier 1 still skips everything.
2. **The agent reasons over read-only tools.** Diet agent prompt v2 gives it three tools:
   - `read_diet_guidance`: the sourced general list (`data/diet_guidance.yaml`: 11 items from the
     Dietary Guidelines for Americans, MyPlate and MedlinePlus), each item cited as `[G#]`. It also
     returns the **cautions** that apply to this patient, each its own `[G#]`. Code works them out
     from the confirmed papers: a food or drink limit, a listed allergy, a special diet, or a
     confirmed medicine that some foods affect (potassium, vitamin K, dairy). Each caution quotes
     the papers and names the foods it concerns.
   - `search_patient_document`: the papers' own food and drink lines `[D#]`.
   - `search_fda_label`: a medicine's label warnings `[L#]`, for example potassium supplements and
     salt substitutes for lisinopril.

   The agent decides which foods to suggest and which to raise with the care team first, and
   writes every line with its citation. In the lisinopril case it may, for example, keep vegetables
   under "include" and say to ask the care team about foods high in potassium.
3. **Code only checks** (`app/diet/checks.py`). A failure is sent back to the agent once with the
   reason, and a second failure shows the code-written list:
   - the agent must have read the guidance;
   - a food that an **allergy, paper-limit or special-diet** caution concerns may appear only in a
     line that cites that caution;
   - every **medicine** caution must be mentioned;
   - a line backed only by general guidance or a label never says it comes from the papers, gives
     no number, and uses no condition word its sources lack;
   - a line citing the papers uses only condition words the papers use;
   - the usual validators run on the diet answer, with a 120-word limit for the list: citations,
     no medicine-change advice, no diagnosis, reading level;
   - lines backed only by the guidance and cautions are checked by code, against their fixed,
     code-written text, using the checks above plus the validators. Lines citing the papers or a
     drug label go to the claims check (support prompt v4). The last gate accepts only verified
     originals, guidance and labels the agent read.
   - Why the split: in live Haiku runs on 2026-12-12, the model checker rejected faithful
     guidance lines, for example "ask before using one" judged as not supporting "ask your care
     team before using a salt substitute". Nearly every diet answer fell back. With the split, 5
     of 6 runs gave the agent's own answer.
4. **The papers win.** Under every diet answer, code adds the papers' own food and drink limits,
   word for word, and a fixed note: general guidance for adults, not from the papers, ask the care
   team or a dietitian before changing what you eat. Citations show "General guidance: <source>"
   or "Diet caution", outlined so they never look like the papers.
5. **Fallback.** The code-written list (`diet_list_reply`) puts every food a caution concerns
   under "Ask your care team first", with the caution.
6. **Switch and place.** `DIET_AGENT`, on by default since 2026-12-12 (owner's instruction). It
   runs only with `SPECIALIST_AGENTS` on, and then the router and planner use v5 and v3.
   - **Recommendations** has its own **"Dietary choices"** section, below the papers' limits. Its
     button sends Ask's fixed `topic: "diet"`. The server then asks its own fixed question,
     straight to the diet agent (no planner or router model), and the safety gate, checks, limits
     and logging run as for any question. The answer shows in place, with its source tags.
   - **Ask** answers diet questions through the planner and router like any other.
   - `/me` says whether the agent is on, so the page offers it only then.

## Alternatives considered

- **The first version: code builds the list, a model rewords it.** Not an agent, and the owner
  rejected it.
- **Let the model use its own nutrition knowledge.** It cannot be checked against a source, and
  ADR-0046 forbids unsourced clinical claims.
- **A separate diet page outside Ask.** It would bypass the orchestrator, the safety gate and the
  validators that every answer goes through.

## Consequences

- **Not evaluated live**, because the Anthropic account had no credits on 2026-12-12. Router v5,
  planner v3, diet v2 and support v3 are drafts in `prompts/PROMPT_LOG.md`. Before turning
  `DIET_AGENT` on:
  - a clinician or dietitian reviews `data/diet_guidance.yaml`, especially whether ordinary foods
    should be cautioned for ACE inhibitors and ARBs alone;
  - run the full-path eval on Haiku, with diet cases added;
  - run the existing cases to check that router v5 and planner v3 do not move other questions.
- One more prompt, three more prompt versions and one more tool to maintain. A diet answer costs
  one agent loop plus the claims check, like any other Ask answer.
- The citation pattern now accepts `[G#]` (`app/qa/answer_text.py`, the validators and the UI).
  Other agents never receive G sources, so a `[G#]` from them fails the "cited but not retrieved"
  check.
- The medicine cautions avoid "raise", "stop" and "change" next to a medicine name, because the
  medicine-advice check refuses those words there and the agent may repeat a caution.
