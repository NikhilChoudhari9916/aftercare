"""Code checks on the diet agent's answer (ADR-0073). The agent decides; these only check.

Each line of a diet answer (a list item or a sentence) is checked against what it cites:
- the agent must have read the guidance, so it knows this patient's cautions;
- a food that an allergy, a food or drink limit in the papers or a special diet concerns may only
  appear in a line that also cites that caution;
- every caution about a medicine must be mentioned somewhere;
- a line backed only by general guidance or a drug label never claims to come from the papers,
  gives no number, and uses no condition word its own sources do not use;
- a line citing the papers uses only condition words the papers use.
`diet_failures` gives the reasons for a retry; `release_diet` is the last gate before the patient.
"""

import re

from app.diet.guidance import HARD_CAUTIONS
from app.qa.answer_text import cited_ids, parse_answer, plain_text
from app.qa.excerpts import Evidence, ExcerptAnswer, _verified_originals, new_condition_terms
from app.qa.sources import GUIDANCE, LABEL, WEB, SourceBook

_CLAIMS_PAPERS = re.compile(
    r"\b(?:your|the) (?:discharge )?papers?\b|\byour (?:doctor|care team) (?:says|said)\b",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z*])")


def _lines(visible: str) -> list[str]:
    """Each list item or sentence that carries its own citation."""
    found: list[str] = []
    for line in visible.splitlines():
        line = line.strip().lstrip("-*• ").strip()
        if line:
            found.extend(part for part in _SENTENCE_END.split(line) if part.strip())
    return found


def guidance_ids(sources: SourceBook) -> frozenset[str]:
    return frozenset(cid for cid, meta in sources.meta.items() if meta["kind"] == GUIDANCE)


def label_ids(sources: SourceBook) -> frozenset[str]:
    return frozenset(cid for cid, meta in sources.meta.items() if meta["kind"] == LABEL)


def web_ids(sources: SourceBook) -> frozenset[str]:
    """Official health pages for the patient's condition (read_condition_diet)."""
    return frozenset(cid for cid, meta in sources.meta.items() if meta["kind"] == WEB)


def _names(word: str, text: str) -> bool:
    return bool(re.search(r"\b" + re.escape(word), text, re.IGNORECASE))


_NUMBER = re.compile(r"\d[\d,.]*\d|\d")
_LIMITS = re.compile(r"(?:limit|avoid|cut down|cut back|reduce|stay away)\b", re.IGNORECASE)
_LIMIT_WORD = re.compile(r"\blimit\b", re.IGNORECASE)


def diet_failures(visible: str, sources: SourceBook) -> list[str]:
    """Plain reasons the answer breaks a diet rule; empty when it keeps them all."""
    general = guidance_ids(sources)
    web = web_ids(sources)
    if not general:
        return ["Call read_diet_guidance first, and cite its [G#] items and cautions."]
    cautions = {cid: meta for cid, meta in sources.meta.items() if meta.get("caution") is not None}
    item_of = {
        cid: meta["item"] for cid, meta in sources.meta.items() if meta.get("item") is not None
    }
    problems: list[str] = []
    cited_anywhere = set(cited_ids(visible))
    for line in _lines(visible):
        ids = set(cited_ids(line))
        if not ids:
            continue
        foods = {item_of[cid] for cid in ids if cid in item_of}
        text = plain_text(line)
        from_web = bool(ids & web)
        for caution_id, meta in cautions.items():
            hard = meta["caution"] in HARD_CAUTIONS
            # A line from an official page names foods in its own words: check those too.
            # A "Limit" or "Avoid" line agrees with a limit, so it suggests nothing; so does a
            # page's hedged "You may be asked to limit ...".
            suggests = not (_LIMITS.match(text.lstrip("-•* ")) or _LIMIT_WORD.search(text))
            named = (
                from_web
                and suggests
                and (
                    meta["caution"] == "special_diet"
                    or any(_names(word, text) for word in meta.get("words", []))
                )
            )
            if hard and (foods & set(meta["foods"]) or named) and caution_id not in ids:
                problems.append(
                    f"A line suggests a food that caution [{caution_id}] concerns. Put it "
                    f"under 'Ask your care team first' and cite [{caution_id}] in that line."
                )
        general_only = ids <= (general | label_ids(sources) | web)
        if general_only:
            if _CLAIMS_PAPERS.search(text) and not ids & set(cautions):
                problems.append(
                    "A line backed only by general guidance or a drug label says it comes from "
                    "the papers or the care team. Say it is general guidance."
                )
            backing = " ".join(sources.texts[cid] for cid in ids if cid in sources.texts)
            flat = backing.replace(",", "")
            unbacked = [n for n in _NUMBER.findall(text) if n.replace(",", "") not in flat]
            if unbacked and not ids & set(cautions):
                problems.append(
                    "A number or amount must come from the source that line cites. Quote "
                    "numbers only as the cited page or the papers give them."
                )
            if new_condition_terms(text, backing):
                problems.append(
                    "A line uses a condition word its cited guidance or label does not use. "
                    "Remove it."
                )
    for caution_id, meta in cautions.items():
        if meta["caution"] == "medicine" and caution_id not in cited_anywhere:
            problems.append(
                f"Caution [{caution_id}] is about one of the patient's medicines. Mention it, "
                "in a line that cites it."
            )
    return list(dict.fromkeys(problems))


def release_diet(raw: str, sources: SourceBook) -> ExcerptAnswer:
    """The diet agent's answer, released only when every source it cites is a verified original
    paper passage, a guidance item or caution, or a drug label it read, and the diet rules hold.
    Blocked answers get the code-written list instead (the caller's fallback)."""
    visible = parse_answer(raw).visible
    ids = list(dict.fromkeys(cited_ids(visible)))
    verified = _verified_originals(ids, sources)
    general = [
        cid for cid in ids if cid in guidance_ids(sources) | label_ids(sources) | web_ids(sources)
    ]
    if not ids or len(verified) + len(general) != len(ids) or diet_failures(visible, sources):
        return ExcerptAnswer("", [], blocked=True)
    paper_part = " ".join(
        line
        for line in _lines(visible)
        if set(cited_ids(line)) and set(cited_ids(line)) <= set(verified)
    )
    passages = " ".join(sources.texts[cid] for cid in verified)
    if paper_part and new_condition_terms(plain_text(paper_part), passages):
        return ExcerptAnswer("", [], blocked=True)
    evidence = [
        Evidence(id=cid, page=int(sources.meta[cid]["page"]), text=sources.texts[cid])
        for cid in verified
    ]
    return ExcerptAnswer(visible, [*verified, *general], evidence=evidence)
