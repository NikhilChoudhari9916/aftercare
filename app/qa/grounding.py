"""Fail-closed checks that each answer claim is supported by its cited paper passages."""

import json
import re
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.config import Settings
from app.llm import LLM
from app.prompts import load_prompt
from app.qa.answer_text import cited_ids, parse_answer, plain_text
from app.qa.validators import Check, Failure, ValidationResult, _care_team_lead, _sentences
from app.summary.profile import ConfirmedProfile

NOT_STATED = "Your uploaded papers don't provide that information."
NO_PURPOSE = "Your uploaded papers don't explain what this medicine is for."
CLARIFY_MEDICINE = "Quick question so I get this right: Which medicine do you mean?"
# Said after a visit window such as "within 7 days" (summary prompt v2). A reviewer model cannot
# confirm an absence, so code checks it: a cited passage must hold a sentence with a time window
# and no date (other visits in the same passage may have dates).
NO_EXACT_DATE = "Your papers don't give an exact date."
A_DATE = re.compile(
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d|"
    r"\b\d{1,2}/\d{1,2}\b|\b\d{4}-\d{2}-\d{2}\b|"
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    re.IGNORECASE,
)
A_WINDOW = re.compile(
    r"\bwithin\s+\w+\s+(?:day|week|month)s?\b|\bin\s+(?:\w+\s+(?:to|or)\s+)?\w+\s+"
    r"(?:day|week|month)s?\b",
    re.IGNORECASE,
)


def window_without_date(passage: str) -> bool:
    """True when one sentence of the passage gives a time window and no date."""
    return any(
        A_WINDOW.search(sentence) and not A_DATE.search(sentence)
        for sentence in re.split(r"(?<=[.!?])\s+", passage)
    )


SAFE_REPLIES = frozenset(
    {
        NOT_STATED,
        NO_PURPOSE,
        CLARIFY_MEDICINE,
        # Historical v7 fixtures; these abstain without asserting medical facts.
        "Your papers and drug labels here don't answer this. Please ask your pharmacist.",
        "Your papers and drug labels here don't answer this. "
        "Please ask your pharmacist before drinking alcohol.",
    }
)
PAPER_ID = re.compile(r"D[1-9]\d*")
SUPPORT_PROMPT = "paper_support_system_prompt_v1.txt"
# v2 adds how to judge a sentence that cites a drug label's general use (ADR-0070); it is used
# only when a claim cites one, so a papers-only answer is judged exactly as before.
LABEL_SUPPORT_PROMPT = "paper_support_system_prompt_v2.txt"
# v2 plus the patient's own schedule as a source (ADR-0076).
SCHEDULE_SUPPORT_PROMPT = "paper_support_system_prompt_v3.txt"
# v3 plus general diet guidance and label warnings in a diet answer (ADR-0073).
GUIDANCE_SUPPORT_PROMPT = "paper_support_system_prompt_v4.txt"
SAFE_FOLLOWUPS = frozenset(
    {
        "What changed?",
        "When do I take it?",
        "When do my papers say to take it?",
        "What dose is listed for this medicine?",
        "What other names does this medicine have?",
        "What follow-up visits are listed?",
        "Which medicine was stopped?",
        "When should I call 911 instead?",
        "What do the papers say about food?",
    }
)


class QuoteEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    quote: str = Field(min_length=1)


class ClaimVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_id: int
    supported: StrictBool
    evidence: list[QuoteEvidence]


class GroundingVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: list[ClaimVerdict]


def _failure(detail: str) -> ValidationResult:
    return ValidationResult(failures=[Failure(check=Check.UNSUPPORTED_CLAIM, detail=detail)])


def _flat(text: str) -> str:
    return " ".join(text.split()).casefold()


def check_paper_support(
    raw: str,
    *,
    profile: ConfirmedProfile,
    retrieved: Mapping[str, str],
    llm: LLM,
    settings: Settings,
    searched_papers: bool | None = None,
    label_ids: frozenset[str] = frozenset(),
    schedule_ids: frozenset[str] = frozenset(),
    guidance_ids: frozenset[str] = frozenset(),
    code_checked_ids: frozenset[str] = frozenset(),
) -> ValidationResult:
    """Judge only the supplied paper evidence; never use memory or outside references.

    The model reviews explicitly enumerated claims. Code requires one verdict per claim and
    verifies that every supporting quote exists in a source that the same claim actually cites.
    An unavailable reviewer, malformed verdict, missing quote or unsupported claim fails closed.
    `label_ids` are drug-label passages this answer may cite for a medicine's general use (a
    purpose question, ADR-0070); they are judged the same way, against their own label text.
    `schedule_ids` are the patient's own schedule (ADR-0076), judged against its own text.
    `guidance_ids` are general diet guidance items and cautions a diet answer may cite (ADR-0073),
    judged against their own text. A sentence that cites only `code_checked_ids` (a diet answer's
    general guidance and cautions, whose fixed, code-written text code has already checked the
    sentence against, ADR-0073) is not sent to the model.
    """

    def citable(cid: str) -> bool:
        return cid in retrieved and (
            bool(PAPER_ID.fullmatch(cid))
            or cid in label_ids
            or cid in schedule_ids
            or cid in guidance_ids
        )

    visible = parse_answer(raw).visible
    if any(not citable(cid) for cid in cited_ids(visible)):
        return _failure("Only retrieved paper citations may be used, even in an abstention.")
    searched = bool(retrieved) if searched_papers is None else searched_papers
    policy_text = plain_text(visible).replace("’", "'")
    if policy_text in SAFE_REPLIES:
        if policy_text != CLARIFY_MEDICINE and not searched:
            return _failure(
                "Search the uploaded papers before concluding that information is absent."
            )
        return ValidationResult()
    lead = _care_team_lead(plain_text(visible), profile)
    claims = []
    abstained = False
    code_checked = False
    for sentence in _sentences(visible):
        text = plain_text(sentence)
        if lead and text == lead:
            continue  # already checked against confirmed paper contact details
        if text.replace("’", "'") in {NOT_STATED, NO_PURPOSE}:
            if not searched:
                return _failure(
                    "Search the uploaded papers before stating that information is absent."
                )
            abstained = True
            continue
        ids = set(cited_ids(sentence))
        if not ids or any(not citable(cid) for cid in ids):
            return _failure(
                "Every factual sentence needs a retrieved paper citation, such as [D1]."
            )
        if text.replace("’", "'") == NO_EXACT_DATE:
            if not any(window_without_date(retrieved.get(cid, "")) for cid in ids):
                return _failure(
                    'Say "Your papers don\'t give an exact date." only with the passage that '
                    "gives the visit as a time window without a date."
                )
            code_checked = True
            continue
        if ids <= code_checked_ids:
            code_checked = True
            continue
        claims.append({"id": len(claims), "text": text, "source_ids": sorted(ids)})
    if not claims and (abstained or code_checked):
        return ValidationResult()
    if not claims:
        return _failure("Use a supported paper fact or the exact not-stated response.")
    ids = {cid for claim in claims for cid in claim["source_ids"]}
    labels = sorted(ids & label_ids)
    schedules = sorted(ids & schedule_ids)
    guidance = sorted(ids & guidance_ids)
    request: dict = {
        "claims": claims,
        "paper_passages": {
            cid: retrieved[cid] for cid in sorted(ids - label_ids - schedule_ids - guidance_ids)
        },
    }
    if labels:
        request["label_passages"] = {cid: retrieved[cid] for cid in labels}
    if schedules:
        request["schedule_passages"] = {cid: retrieved[cid] for cid in schedules}
    if guidance:
        request["guidance_passages"] = {cid: retrieved[cid] for cid in guidance}
    if guidance_ids:
        prompt = GUIDANCE_SUPPORT_PROMPT  # it knows schedules and labels too
    elif schedules:
        prompt = SCHEDULE_SUPPORT_PROMPT
    else:
        prompt = LABEL_SUPPORT_PROMPT if labels else SUPPORT_PROMPT
    try:
        report = llm.extract(
            model=settings.model_fast,
            system=load_prompt(prompt),
            user=json.dumps(request),
            schema=GroundingVerdict,
            # Each claim needs its own verdict and quotes: an answer about several medicines has
            # several claims, and a reply cut off at the limit would fail closed (ADR-0070).
            max_tokens=max(
                settings.support_check_max_tokens,
                settings.support_check_tokens_per_claim * len(claims),
            ),
        )
    except Exception:  # reviewer problems must never let an unverified answer through
        return _failure("Paper support could not be verified. Use only supported facts or abstain.")
    if not isinstance(report, GroundingVerdict):
        return _failure("The paper-support verdict was unreadable.")
    if sorted(v.claim_id for v in report.claims) != list(range(len(claims))):
        return _failure("Every answer claim must be checked exactly once.")
    for verdict in report.claims:
        if not verdict.supported or not verdict.evidence:
            return _failure(
                "A claim is not directly supported by its cited paper. Remove it or abstain."
            )
        allowed = claims[verdict.claim_id]["source_ids"]
        for proof in verdict.evidence:
            if (
                proof.source_id not in allowed
                or not _flat(proof.quote)
                or _flat(proof.quote) not in _flat(retrieved[proof.source_id])
            ):
                return _failure(
                    "Supporting quotes must occur in the paper passages that claim cites."
                )
    return ValidationResult()
