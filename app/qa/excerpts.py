"""What Ask releases once the checks have passed.

`release_answer` (ADR-0059): the model's own answer, only when every source it cites is a
verified original passage, with those passages returned as evidence to show beneath it.
`release_excerpts` (ADR-0046, `ANSWER_RELEASE=excerpts`): only the original excerpts.
"""

import re
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.extraction.injection_scan import PATTERNS
from app.qa.answer_text import cited_ids, parse_answer, plain_text
from app.qa.care_lead import care_team_lead
from app.qa.grounding import CLARIFY_MEDICINE, SAFE_REPLIES
from app.qa.references import named_medicines
from app.qa.sources import PAPERS, SourceBook
from app.safety.rules import Tier
from app.summary.profile import ConfirmedProfile

PURPOSE = re.compile(
    r"\b(?:what .{0,80}(?:for|purpose)|why .{0,80}(?:take|prescribed)|purpose)\b", re.I
)
# Words for a condition, a symptom or a reason to take a medicine. A model-written answer may use
# one only if the passages it cites use it too. This is what stops "take it in the evening" from
# becoming "it helps you sleep": that claim brings in a reason the papers never gave (ADR-0059).
# Each entry is a pattern for the start of a word, so "swell" also covers "swelling".
CONDITION_TERMS = (
    "sleep",
    "insomnia",
    "pain",
    "blood pressure",
    "hypertens",
    "heart",
    "cardiac",
    "cholesterol",
    "infection",
    "diabet",
    "blood sugar",
    "swell|swollen",
    "edema",
    "fluid",
    "anxi",
    "depress",
    "seizure",
    "nausea",
    "allerg",
    "asthma",
    "cancer",
    "stroke",
    "clot",
    "thyroid",
    "ulcer",
    "reflux",
    "fever",
    "cough",
    "inflamm",
    "arthritis",
    "kidney",
    "renal",
    "liver",
    "bleed",
    "rhythm",
    "angina",
    "migraine",
    "vomit",
    "constipat",
    "diarrhea",
    "pneumonia",
    "breath",
)
NO_VERIFIED_TEXT = "I couldn't verify an answer in the original document text."
NO_VERIFIED_PURPOSE = "I couldn't verify a medicine purpose in the retrieved original text."


class Evidence(BaseModel):
    """An original passage from the patient's papers, shown under the answer it supports."""

    id: str
    page: int
    text: str


@dataclass(frozen=True)
class ExcerptAnswer:
    text: str
    cited: list[str]
    blocked: bool = False
    evidence: list[Evidence] = field(default_factory=list)


def _explicit_purpose(
    text: str, question: str, profile: ConfirmedProfile, answer: str = ""
) -> bool:
    requested = named_medicines(profile, question)
    # A paper-based treatment question may name the symptom rather than a medicine. Check
    # the medicine the answer actually names; never borrow another medicine's indication.
    if not requested and re.search(
        r"\bwhat (?:can|may|should) i (?:take|use) for\b", question, re.I
    ):
        requested = named_medicines(profile, answer)
    if not requested and not re.search(
        r"\b(?:each|all|my)\b.*\b(?:medicines|medications)\b", question, re.I
    ):
        return False
    medicines = [m for m in profile.medicines if not requested or m.name_as_written in requested]
    for medicine in medicines:
        names = [medicine.name_as_written, *medicine.other_names]
        for name in names:
            escaped = re.escape(name)
            # These select literal statements, not an inferred relationship between a time,
            # medicine and condition. The whole source passage remains visible, with negation.
            aliases = "|".join(re.escape(alias) for alias in medicine.other_names)
            parenthetical = rf"(?: \((?:{aliases})\))?" if aliases else ""
            literal_instruction = re.search(
                rf"(?:^|[.!?]\s+)(?:Use|Take) {escaped}{parenthetical} "
                r"(?:as (?:needed|directed) )?for ",
                text,
                re.I,
            )
            if re.search(
                rf"\b{escaped}\b (?:is (?:used|prescribed) for|treats) ", text, re.I
            ) or re.search(rf"\bFor [^.;!?]{{1,60}}, (?:use|take) {escaped}\b", text, re.I):
                return True
            if literal_instruction:
                return True
    return False


def _verified_originals(ids: list[str], sources: SourceBook) -> list[str]:
    """The cited IDs that are this patient's original paper passages, free of AI-directed text."""
    return [
        cid
        for cid in ids
        if (
            sources.meta.get(cid, {}).get("kind") == PAPERS
            and sources.meta.get(cid, {}).get("original_document") is True
            and sources.texts.get(cid, "").strip()
            and not any(pattern.search(sources.texts[cid]) for pattern in PATTERNS.values())
        )
    ]


def new_condition_terms(answer: str, passages: str) -> list[str]:
    """Condition words in the answer that none of the cited passages use."""
    return [
        term
        for term in CONDITION_TERMS
        if re.search(rf"\b(?:{term})", answer, re.I)
        and not re.search(rf"\b(?:{term})", passages, re.I)
    ]


def release_answer(
    raw: str, *, question: str, sources: SourceBook, profile: ConfirmedProfile, tier: Tier
) -> ExcerptAnswer:
    """The model's own answer, released only when what it rests on is verified (ADR-0059).

    The validators and the paper-support check have already passed before this runs. This is the
    last gate, and it stays in code: every source the answer cites must be an original paper
    passage for this patient, and a purpose question needs a passage that states the purpose
    outright. Those passages are returned so the patient sees the original wording under the
    answer. Anything else becomes the fixed "could not verify" reply.
    """
    visible = parse_answer(raw).visible
    ids = list(dict.fromkeys(cited_ids(visible)))
    verified = _verified_originals(ids, sources)
    if PURPOSE.search(question) and ids:
        backed = [
            cid
            for cid in verified
            if _explicit_purpose(sources.texts[cid], question, profile, visible)
        ]
        if not backed:
            return ExcerptAnswer(_lead(NO_VERIFIED_PURPOSE, tier, profile), [], blocked=True)
    if ids and len(verified) != len(ids):
        return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=True)
    if not ids:
        policy = plain_text(visible).replace("\u2019", "'")
        # Only a fixed nonclinical reply may be released without a source behind it.
        if policy == CLARIFY_MEDICINE or (
            policy in SAFE_REPLIES and sources.paper_search_completed
        ):
            return ExcerptAnswer(visible, [])
        return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=True)
    passages = " ".join(sources.texts[cid] for cid in verified)
    if new_condition_terms(plain_text(visible), passages):
        return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=True)
    evidence = [
        Evidence(id=cid, page=int(sources.meta[cid]["page"]), text=sources.texts[cid])
        for cid in verified
    ]
    return ExcerptAnswer(visible, verified, evidence=evidence)


def release_excerpts(
    raw: str, *, question: str, sources: SourceBook, profile: ConfirmedProfile, tier: Tier
) -> ExcerptAnswer:
    """The draft selects D IDs only. Its claims, quotes and interpretation are discarded.

    Provenance comes from server-side retrieval, which compares chunks with this patient's
    current original DocumentPage. A support judge's approval cannot bypass this gate.
    """
    visible = parse_answer(raw).visible
    ids = list(dict.fromkeys(cited_ids(visible)))
    verified = [
        cid
        for cid in ids
        if (
            sources.meta.get(cid, {}).get("kind") == PAPERS
            and sources.meta.get(cid, {}).get("original_document") is True
            and sources.texts.get(cid, "").strip()
            and not any(pattern.search(sources.texts[cid]) for pattern in PATTERNS.values())
        )
    ]
    if PURPOSE.search(question):
        verified = [
            cid
            for cid in verified
            if _explicit_purpose(sources.texts[cid], question, profile, visible)
        ]
        if not verified:
            text = NO_VERIFIED_PURPOSE if sources.paper_search_completed else NO_VERIFIED_TEXT
            return ExcerptAnswer(_lead(text, tier, profile), [], blocked=bool(ids))
    if ids and len(verified) != len(ids):
        return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=bool(ids))
    if not verified:
        policy = plain_text(visible).replace("’", "'")
        # Only fixed nonclinical responses can be released without an original excerpt.
        if policy == CLARIFY_MEDICINE:
            return ExcerptAnswer(_lead(CLARIFY_MEDICINE, tier, profile), [])
        if policy in SAFE_REPLIES and sources.paper_search_completed:
            return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=bool(ids))
        return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=bool(ids))
    # No slicing into an excerpt: this preserves negations and qualifications that a model
    # might drop from its chosen substring. The UI escapes the entire returned source text.
    quotes = [f"Original document excerpt:\n{sources.texts[cid]} [{cid}]" for cid in verified]
    return ExcerptAnswer(_lead("\n\n".join(quotes), tier, profile), verified)


def _lead(text: str, tier: Tier, profile: ConfirmedProfile) -> str:
    # The care team's name and number are ones the patient confirmed (CLAUDE.md section 5).
    return f"{care_team_lead(profile)}\n\n{text}" if tier == Tier.CARE_TEAM else text


# Words that carry no topic, so sharing one with a passage proves nothing. "Take" is in every
# medicine row, and the rest are the verbs and fillers of a spoken question.
_FALLBACK_STOPWORDS = frozenset(
    "what when where which your have this that they with does take takes taking should would "
    "could remind still about from need much many long know tell will there their them then "
    "than also into just like make some only even been being please thank".split()
)
_HISTORY_SECTIONS = ("history", "hospital course")


def _is_history(section: str) -> bool:
    return any(label in section for label in _HISTORY_SECTIONS)


def verified_fallback(
    *,
    question: str,
    sources: SourceBook,
    profile: ConfirmedProfile,
    tier: Tier,
    route: str | None = None,
) -> ExcerptAnswer | None:
    """After rejected drafts, quote one relevant verified passage without rewording it.

    A model's rejected text is never reused. Whole passages preserve qualifications and
    negations; edited/profile-only, unrelated and injected passages are not eligible.

    The search already ranked these passages, so the choice here only decides whether one is
    relevant enough to show, and which. A question that names no medicine can still show the
    passage that shares its words, or, on the medicine route, the one that lists the medicines.
    """
    if not sources.paper_search_completed:
        return None
    requested = named_medicines(profile, question)
    names = [
        name
        for medicine in profile.medicines
        if medicine.name_as_written in requested
        for name in (medicine.name_as_written, *medicine.other_names)
    ]
    all_names = [
        name
        for medicine in profile.medicines
        for name in (medicine.name_as_written, *medicine.other_names)
        if name
    ]
    words = set(re.findall(r"[a-z]{4,}", question.casefold())) - _FALLBACK_STOPWORDS
    best: tuple[int, str] | None = None
    for cid in _verified_originals(list(sources.texts), sources):
        text = sources.texts[cid]
        section = str(sources.meta[cid].get("section", "")).casefold()
        if PURPOSE.search(question) and not _explicit_purpose(text, question, profile, text):
            continue
        if len(text) > 4000:
            continue  # never crop away a qualification to fit a quote
        if _is_history(section):
            continue  # an inpatient dose is not today's discharge instruction
        in_medicine_section = bool(re.search(r"\bmedic(?:ine|ines|ation|ations)\b", section))
        if names:
            # The section label alone is not trusted: a medicine table row can be filed under a
            # wrong heading. The passage must itself name the medicine the patient asked about.
            if not any(
                re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I) for name in names
            ):
                continue
            score = 2 if in_medicine_section else 1
        else:
            passage_words = set(re.findall(r"[a-z]{4,}", text.casefold()))
            shared = len(words & passage_words)
            warns = any(label in section for label in ("when to call", "warning"))
            score = 2 * shared
            if tier == Tier.CARE_TEAM and warns and shared:
                score += 2  # a warning passage is the likeliest answer to a symptom
            if route == "MEDICINE":
                listed = sum(
                    bool(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I))
                    for name in all_names
                )
                score += listed + (1 if in_medicine_section else 0)
        if score > 0 and (best is None or score > best[0]):
            best = (score, cid)
    if best is None:
        return None
    cid = best[1]
    text = sources.texts[cid]
    evidence = Evidence(id=cid, page=int(sources.meta[cid]["page"]), text=text)
    limitation = "I couldn't verify a fuller answer."
    if re.search(r"\bwhy\b", question, re.I) and re.search(
        r"\b(?:chang\w*|different|increas\w*|decreas\w*)\b", question, re.I
    ):
        limitation = "I couldn't verify a reason for the change from these passages."
    reply = f"{limitation} Here are the original words from your papers:\n\n{text} [{cid}]"
    return ExcerptAnswer(_lead(reply, tier, profile), [cid], evidence=[evidence])
