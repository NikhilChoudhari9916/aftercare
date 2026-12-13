"""What Ask releases once the checks have passed.

`release_answer` (ADR-0059): the model's own answer, only when every source it cites is a
verified original passage, with those passages returned as evidence to show beneath it.
`release_excerpts` (ADR-0046, `ANSWER_RELEASE=excerpts`): only the original excerpts.

Whether a question asks what a medicine is for comes from the router's or the planner's reading
of it (`ask`, ADR-0070), never from its wording; these checks then hold the answer to it.
"""

import re
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.extraction.injection_scan import PATTERNS
from app.qa.abbreviation_answers import KEY as ABBREVIATIONS
from app.qa.answer_text import cited_ids, parse_answer, plain_text
from app.qa.care_lead import care_team_lead
from app.qa.grounding import CLARIFY_MEDICINE, SAFE_REPLIES
from app.qa.references import named_medicines
from app.qa.sources import LABEL, PAPERS, SCHEDULE, SourceBook
from app.qa.text import tokens
from app.qa.validators import _sentences
from app.safety.rules import Tier
from app.summary.profile import ConfirmedProfile

PURPOSE_ASK = "PURPOSE"  # the reading of a question that asks what a medicine is for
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
# A plain word may explain a medical one ("edema (swelling)"), so in a sentence about a drug
# label a condition word counts as supported when the label uses it or one of these medical twins.
PLAIN_TWINS = {
    "swell|swollen": "swell|swollen|edema|oedema",
    "fluid": "fluid|edema|oedema|diure",
    "blood pressure": "blood pressure|hypertens|hypotens",
    "heart": "heart|cardi|coronary|angina|myocard",
    "kidney": "kidney|renal|nephr",
    "liver": "liver|hepat|cirrho",
    "clot": "clot|thromb|embol",
    "rhythm": "rhythm|arrhythm|fibrillat",
    "cholesterol": "cholesterol|lipid|lipoprotein",
    "pain": "pain|analges",
    "fever": "fever|pyre",
    "breath": "breath|dyspn|respirat",
    "blood sugar": "blood sugar|glucose|glycem|diabet",
    "allerg": "allerg|hypersensitiv",
    "sleep": "sleep|insomni|hypnotic",
}
# "type 2 diabetes" is a name, not an amount: allowed when the label itself says it.
DISEASE_TYPE = re.compile(r"\btype [12]\b", re.IGNORECASE)
_GENERAL = re.compile(r"\b(?:in general|generally)\b", re.IGNORECASE)
_PERSONAL = re.compile(r"\b(?:you|your|yours|yourself)\b", re.IGNORECASE)
# These describe the interface or the request, not a topic in a discharge passage.
FALLBACK_FILLER_WORDS = frozenset(
    "paper document say said written listed list explain tell please much often myself up".split()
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


def purpose_medicines(
    profile: ConfirmedProfile, question: str, focus: str | None, answer: str = ""
) -> list[str]:
    """The medicines a purpose question is about: the one the reading settled on, else those the
    question names, else those the answer names ("why do I take these?" or "what can I take for
    pain?" name none). A passage must state the purpose of one of these, so an answer never
    borrows another medicine's purpose, and a medicine that is not the patient's gets none."""
    if focus:
        return [focus]
    return named_medicines(profile, question) or named_medicines(profile, answer)


def _explicit_purpose(text: str, profile: ConfirmedProfile, requested: list[str]) -> bool:
    medicines = [m for m in profile.medicines if m.name_as_written in requested]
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


def with_abbreviation_meanings(passages: str) -> str:
    """The passages plus the meaning of each abbreviation they use, from the app's verified key,
    so an answer may say "shortness of breath" for the papers' "SOB" (as the schedule source
    does since #108). Used only for the condition-word check, never shown as evidence."""
    meanings = [
        entry["meaning"]
        for term, entry in ABBREVIATIONS.items()
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", passages)
    ]
    return " ".join([passages, *meanings])


def unsupported_terms(phrase: str, label_text: str) -> list[str]:
    """Condition words in the phrase that the label supports neither directly nor through a
    medical twin (ADR-0059's rule, allowing a plain explanation of a medical word)."""
    missing = []
    for term in CONDITION_TERMS:
        if not re.search(rf"\b(?:{term})", phrase, re.I):
            continue
        twins = PLAIN_TWINS.get(term, term)
        if not re.search(rf"\b(?:{twins})", label_text, re.I):
            missing.append(term)
    return missing


def _label_ids(ids: list[str], sources: SourceBook) -> list[str]:
    """The cited IDs that are drug-label passages the app looked up for this question."""
    return [
        cid
        for cid in ids
        if sources.meta.get(cid, {}).get("kind") == LABEL and sources.texts.get(cid, "").strip()
    ]


def _without_named_types(text: str, label_text: str) -> str:
    """The text without disease types ("type 2") that the label itself names."""
    named = {m.casefold() for m in DISEASE_TYPE.findall(label_text)}
    return DISEASE_TYPE.sub(lambda m: "" if m.group(0).casefold() in named else m.group(0), text)


def general_label_sentences(
    visible: str, labels: list[str], sources: SourceBook, profile: ConfirmedProfile
) -> bool:
    """Every sentence that cites a drug label says only what that one medicine is generally used
    for (ADR-0070): "In general" or "generally", the medicine its label is for and no other, no
    "you" or "your", no number, no label source mixed with the papers, and no condition word the
    label lacks (a plain twin of a medical word is fine)."""
    wanted = set(labels)
    for sentence in _sentences(visible):
        ids = set(cited_ids(sentence))
        if not ids & wanted:
            continue
        if not ids <= wanted:
            return False  # one sentence citing both could pass the label's words off as the papers'
        text = plain_text(sentence)
        label_text = " ".join(sources.texts[cid] for cid in ids)
        bare = _without_named_types(text, label_text)
        if not _GENERAL.search(text) or _PERSONAL.search(text) or re.search(r"\d", bare):
            return False
        medicines = {sources.meta[cid].get("medicine") for cid in ids}
        if set(named_medicines(profile, text)) != medicines:
            return False
        if unsupported_terms(text, label_text):
            return False
    return True


MEDICINE_ROW_SECTION = "Original medicine-list entry"  # app/tools/paper_medicines.py


def _paper_purposes_backed(
    visible: str, labels: list[str], backed: list[str], sources: SourceBook
) -> bool:
    """In a purpose answer that also cites a drug label, a sentence citing the papers that uses a
    condition word must cite a passage stating the purpose outright, or the medicine's own row in
    the papers' medicine list. Otherwise a label line would let an unsupported paper purpose
    ("furosemide is for your heart", from a hospital-course passage) through (ADR-0070)."""
    for sentence in _sentences(visible):
        ids = set(cited_ids(sentence))
        if not ids or ids & set(labels):
            continue
        text = plain_text(sentence)
        if not any(re.search(rf"\b(?:{term})", text, re.I) for term in CONDITION_TERMS):
            continue
        if not any(
            cid in backed or sources.meta.get(cid, {}).get("section") == MEDICINE_ROW_SECTION
            for cid in ids
        ):
            return False
    return True


def new_condition_terms(answer: str, passages: str) -> list[str]:
    """Condition words in the answer that none of the cited passages use."""
    return [
        term
        for term in CONDITION_TERMS
        if re.search(rf"\b(?:{term})", answer, re.I)
        and not re.search(rf"\b(?:{term})", passages, re.I)
    ]


def release_answer(
    raw: str,
    *,
    question: str,
    sources: SourceBook,
    profile: ConfirmedProfile,
    tier: Tier,
    ask: str,
    focus: str | None = None,
) -> ExcerptAnswer:
    """The model's own answer, released only when what it rests on is verified (ADR-0059).

    The validators and the paper-support check have already passed before this runs. This is the
    last gate, and it stays in code: every source the answer cites must be an original paper
    passage for this patient, and a purpose question needs a passage that states the purpose
    outright. The one exception (ADR-0070): a purpose question may cite a drug label, only in
    sentences that say what one medicine is generally used for. The paper passages are returned
    so the patient sees the original wording under the answer. Anything else becomes the fixed
    "could not verify" reply.
    """
    visible = parse_answer(raw).visible
    ids = list(dict.fromkeys(cited_ids(visible)))
    verified = _verified_originals(ids, sources)
    # A drug label may back only a purpose question, and only as general information (ADR-0070).
    labels = _label_ids(ids, sources) if ask == PURPOSE_ASK else []
    if labels and not general_label_sentences(visible, labels, sources, profile):
        return ExcerptAnswer(_lead(NO_VERIFIED_PURPOSE, tier, profile), [], blocked=True)
    if ask == PURPOSE_ASK and ids:
        requested = purpose_medicines(profile, question, focus, visible)
        backed = [
            cid for cid in verified if _explicit_purpose(sources.texts[cid], profile, requested)
        ]
        if not backed and not labels:
            return ExcerptAnswer(_lead(NO_VERIFIED_PURPOSE, tier, profile), [], blocked=True)
        if labels and not _paper_purposes_backed(visible, labels, backed, sources):
            return ExcerptAnswer(_lead(NO_VERIFIED_PURPOSE, tier, profile), [], blocked=True)
    # The patient's own schedule, which code wrote, may back a sentence too (ADR-0076).
    schedules = [cid for cid in ids if sources.meta.get(cid, {}).get("kind") == SCHEDULE]
    if ids and len(verified) + len(labels) + len(schedules) != len(ids):
        return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=True)
    if not ids:
        policy = plain_text(visible).replace("\u2019", "'")
        # Only a fixed nonclinical reply may be released without a source behind it.
        if policy == CLARIFY_MEDICINE or (
            policy in SAFE_REPLIES and sources.paper_search_completed
        ):
            return ExcerptAnswer(visible, [])
        return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=True)
    # Sentences that cite the papers may use only condition words the papers use; the label
    # sentences were checked against their own labels above. A schedule sentence may use only
    # the schedule's own words, which name no condition.
    general = set(labels) | set(schedules)
    paper_part = " ".join(
        sentence for sentence in _sentences(visible) if not set(cited_ids(sentence)) & general
    )
    passages = " ".join(sources.texts[cid] for cid in verified)
    if new_condition_terms(plain_text(paper_part), with_abbreviation_meanings(passages)):
        return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=True)
    schedule_part = " ".join(
        sentence
        for sentence in _sentences(visible)
        if set(cited_ids(sentence)) & set(schedules) and not set(cited_ids(sentence)) & set(labels)
    )
    # A sentence citing the schedule and the papers together may use the papers' words too.
    schedule_text = " ".join([*(sources.texts[cid] for cid in schedules), passages])
    if schedule_part and new_condition_terms(plain_text(schedule_part), schedule_text):
        return ExcerptAnswer(_lead(NO_VERIFIED_TEXT, tier, profile), [], blocked=True)
    evidence = [
        Evidence(id=cid, page=int(sources.meta[cid]["page"]), text=sources.texts[cid])
        for cid in verified
    ]
    return ExcerptAnswer(visible, [*verified, *labels, *schedules], evidence=evidence)


def release_excerpts(
    raw: str,
    *,
    question: str,
    sources: SourceBook,
    profile: ConfirmedProfile,
    tier: Tier,
    ask: str,
    focus: str | None = None,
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
    if ask == PURPOSE_ASK:
        requested = purpose_medicines(profile, question, focus, visible)
        verified = [
            cid for cid in verified if _explicit_purpose(sources.texts[cid], profile, requested)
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


def instruction_sentences(question: str, text: str, section: str) -> str:
    """Narrow a multi-topic home-instruction excerpt only at complete sentence boundaries.

    Keep the whole passage for medicines, warnings, ambiguous punctuation or dependent
    references. Never shorten a selected sentence's 'unless', 'while' or 'only after' clause.
    The full retrieved passage remains the evidence, so the UI can show its context.
    """
    if "instruction" not in section.casefold():
        return text
    if re.search(r"\b(?:this|these|those|it|they|them|above|below|except)\b", text, re.I):
        return text
    if re.search(r"\S[ \t]{2,}\S|\b(?:hospital course|medicine list)\b", text, re.I):
        return text
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text.strip())
    if any(not sentence.endswith((".", "!", "?")) for sentence in sentences):
        return text
    words = (
        set(tokens(question))
        - FALLBACK_FILLER_WORDS
        - {"take", "can", "should", "do", "does", "use", "help", "have", "after", "before"}
    )
    selected = [sentence for sentence in sentences if words & set(tokens(sentence))]
    # For a multi-part question keep at least two complete matching sentences.
    minimum = 2 if re.search(r"\band\b", question, re.I) else 1
    if len(selected) < minimum or len(selected) == len(sentences):
        return text
    return "\n\n".join(selected)


def _is_warning(sources: SourceBook, cid: str) -> bool:
    section = str(sources.meta[cid].get("section", "")).casefold()
    return any(label in section for label in ("when to call", "warning"))


def verified_fallback(
    *,
    question: str,
    sources: SourceBook,
    profile: ConfirmedProfile,
    tier: Tier,
    ask: str,
    focus: str | None = None,
    route: str | None = None,
) -> ExcerptAnswer | None:
    """After rejected drafts, quote one relevant verified passage without rewording it.

    A model's rejected text is never reused. Whole passages preserve qualifications and
    negations; edited/profile-only, unrelated and injected passages are not eligible.
    """
    if not sources.paper_search_completed:
        return None
    requested = [focus] if focus else named_medicines(profile, question)
    names = [
        name
        for medicine in profile.medicines
        if medicine.name_as_written in requested
        for name in (medicine.name_as_written, *medicine.other_names)
    ]
    words = set(tokens(question)) - FALLBACK_FILLER_WORDS
    candidates: list[tuple[int, str]] = []
    for cid in _verified_originals(list(sources.texts), sources):
        text = sources.texts[cid]
        # Only a medicine the reading or the question names: a passage is never picked for
        # stating some other medicine's purpose (the rejected drafts are not reused).
        if ask == PURPOSE_ASK and not _explicit_purpose(
            text, profile, purpose_medicines(profile, question, focus)
        ):
            continue
        section = str(sources.meta[cid].get("section", "")).casefold()
        if len(text) > 4000 or any(label in section for label in ("history", "hospital course")):
            continue  # never crop qualifications or present inpatient history as current care
        if names:
            if not re.search(r"\bmedic(?:ine|ines|ation|ations)\b", section):
                continue
            relevant = any(
                re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I) for name in names
            )
        else:
            relevant = bool(words & set(tokens(text)))
        score = 2 * len(words & set(tokens(f"{section} {text}")))
        if (
            tier == Tier.CARE_TEAM
            and any(label in section for label in ("when to call", "warning"))
            and words & set(tokens(text))
        ):
            score += 2  # keep a matching care-team warning ahead of a general medicine list
        if not names and route == "MEDICINE":
            # The router supplies intent, never medical facts. A conversational list request
            # may share no words with the table. Count each confirmed medicine only once.
            listed = sum(
                any(
                    re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I)
                    for name in (medicine.name_as_written, *medicine.other_names)
                    if name
                )
                for medicine in profile.medicines
            )
            relevant = relevant or listed > 0
            score += listed + int(
                listed > 0 and bool(re.search(r"\bmedic(?:ine|ines|ation|ations)\b", section))
            )
        if relevant:
            candidates.append((score, cid))
    if not candidates:
        return None
    if tier == Tier.CARE_TEAM:
        # A symptom that needs the care team is answered by the papers' own warning, not by
        # the medicine list that the medicine route's bonus would otherwise rank first.
        warnings = [
            (score, cid)
            for score, cid in candidates
            if _is_warning(sources, cid) and words & set(tokens(sources.texts[cid]))
        ]
        candidates = warnings or candidates
    # Rank question overlap and medicine-route evidence; keep source order on a tie.
    _, cid = max(candidates, key=lambda item: item[0])
    text = sources.texts[cid]
    evidence = Evidence(id=cid, page=int(sources.meta[cid]["page"]), text=text)
    narrowed = instruction_sentences(question, text, str(sources.meta[cid].get("section", "")))
    if tier in (Tier.GENERAL, Tier.CARE_TEAM) and ask != PURPOSE_ASK and narrowed != text:
        return ExcerptAnswer(
            _lead(f"Original instructions from your papers:\n\n{narrowed} [{cid}]", tier, profile),
            [cid],
            evidence=[evidence],
        )
    limitation = "I couldn't verify a fuller answer."
    if re.search(r"\bwhy\b", question, re.I) and re.search(
        r"\b(?:chang\w*|different|increas\w*|decreas\w*)\b", question, re.I
    ):
        limitation = "I couldn't verify a reason for the change from these passages."
    reply = f"{limitation} Here are the original words from your papers:\n\n{text} [{cid}]"
    return ExcerptAnswer(_lead(reply, tier, profile), [cid], evidence=[evidence])
