# ADR-0079: Diet advice for the condition the papers name, from official health pages

- **Status:** Accepted by the project owner's instruction, 2026-12-12 (team review pending)
- **Date:** 2026-12-12
- **Deciders:** Nikhil (owner), built with Claude
- **Builds on:** ADR-0073 (diet agent). Changes ADR-0046 only for diet answers, as below.

## Context

The diet agent (ADR-0073) gave every patient the same short general healthy-eating list plus their
own cautions. On the hosted demo the owner found that wrong: a heart-failure patient should get
heart-failure advice. He asked for the agent to take the condition from the discharge papers,
fetch what to eat and avoid for it, and show where each line came from. He chose official sites
only.

## Decision

1. A new read-only tool, `read_condition_diet` (`app/diet/condition_sources.py`), takes the
   condition in the papers' own words. It matches it against `data/condition_diet_sources.yaml`
   (COPD, heart failure, heart attack, high blood pressure, atrial fibrillation, diabetes, kidney
   disease, pneumonia), or else asks the MedlinePlus health-topic search. It fetches at most two
   pages, only over https and only from medlineplus.gov, www.nhlbi.nih.gov and www.niddk.nih.gov
   (also after redirects), and keeps only each page's own sentences about food and drink, word for
   word. A page that cannot be read is skipped; nothing is invented. Pages are cached in memory.
2. Each page is a source `[W#]`, shown as a tag with the page's title that links to the page.
   No patient text is sent anywhere: only the condition words go to the NIH search.
3. Diet prompt v3: find the condition the papers state as the diagnosis or reason for the stay
   (a passing mention does not count), quote it with its `[D#]`, call `read_condition_diet`, then
   write the papers' limits, what to eat and what to limit, each line cited, in the page's own
   words with its hedges. With no stated condition or no page, it uses ADR-0073's general list.
4. Checks, all code: every ADR-0073 caution rule applies to the pages' foods too (a food that an
   allergy, a paper limit or a special diet concerns must sit in an "Ask your care team first"
   line citing that caution; a "Limit ..." line agrees with a limit); a number must appear in the
   page it cites; the claims check (support v4) judges each `[W#]` line against its page only.
   A failed draft is retried once with the reason, then the code-written list is shown.
5. The footer says the food advice comes from official health pages for the condition the papers
   list, not from the papers, and the papers' limits still come first.

## Consequences

- Answers depend on live NIH pages: a page that changes its layout may yield no sentences, and the
  answer then falls back to the general list.
- The server needs outbound https to those three sites.
- Live check (claude-haiku-5-5, patient 1 with its real "Principal diagnosis" line, 4 runs,
  2026-12-12): 4 of 4 answered by the agent with heart-failure advice from two NHLBI pages, two
  after one retry. One run each; no full eval.
- "What foods should I avoid?" typed freely was once routed to SUMMARY by router v5; the Dietary
  choices button sends the fixed diet topic and is not affected.
- Clinician review of the page list is pending, like ADR-0073's guidance.
