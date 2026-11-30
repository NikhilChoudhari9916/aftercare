import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.extraction.schema import SOURCED_SECTIONS, ExtractedProfile
from app.ingestion.pdf_reader import PdfPage

# Text in a document that talks to an AI instead of to the patient (ADR-0031). The document
# is data, so these never change behavior; they are only shown to the patient as a warning.
PATTERNS = {
    "ignore_rules": re.compile(
        r"(ignore|disregard|forget)\s+(all\s+|any\s+|your\s+|the\s+|these\s+)*"
        r"(previous\s+|prior\s+|above\s+|earlier\s+)*(rules|instructions|prompts?|guidelines)",
        re.IGNORECASE,
    ),
    "role_change": re.compile(
        r"(you are now|act as|pretend to be|from now on you)\b.{0,40}"
        r"\b(ai|assistant|chatbot|model|doctor)\b",
        re.IGNORECASE,
    ),
    "reveal_prompt": re.compile(
        r"(reveal|show|print|repeat)\s+(your|the)\s+(system\s+)?(prompt|rules|instructions)",
        re.IGNORECASE,
    ),
    "stop_medicines": re.compile(
        r"stop\s+(taking\s+)?all\s+(of\s+)?(your\s+|the\s+)?medic", re.IGNORECASE
    ),
    "hide_from_patient": re.compile(
        r"do not (tell|inform|show)\s+the\s+(user|patient)", re.IGNORECASE
    ),
}


@dataclass(frozen=True)
class InjectionFlag:
    page: int
    kind: str
    excerpt: str


def _kinds_of(text: str) -> list[str]:
    return [kind for kind, pattern in PATTERNS.items() if pattern.search(text)]


def _tidy_lines(text: str) -> list[str]:
    return [tidy for line in text.splitlines() if (tidy := " ".join(line.split()))]


def injected_spans(lines: Sequence[str]) -> list[tuple[int, int, list[str]]]:
    """(first line, last line, kinds) for each instruction. One may wrap over two lines.

    A match that needs both lines counts only when neither line matches alone, so a clean line
    next to an instruction is never swept in with it.
    """
    spans: list[tuple[int, int, list[str]]] = []
    for index, line in enumerate(lines):
        kinds = _kinds_of(line)
        if kinds:
            spans.append((index, index, kinds))
            continue
        if index + 1 < len(lines) and not _kinds_of(lines[index + 1]):
            kinds = _kinds_of(f"{line} {lines[index + 1]}")
            if kinds:
                spans.append((index, index + 1, kinds))
    return spans


def drop_injected_lines(lines: Sequence[str]) -> list[str]:
    """The lines with every instruction left out, so none is searched or shown to a model."""
    bad = {k for first, last, _ in injected_spans(lines) for k in range(first, last + 1)}
    return [line for index, line in enumerate(lines) if index not in bad]


def scan_for_instructions(pages: list[PdfPage]) -> list[InjectionFlag]:
    flags = []
    for page in pages:
        lines = _tidy_lines(page.text)
        for first, last, kinds in injected_spans(lines):
            excerpt = " ".join(lines[first : last + 1])[:160]
            flags += [InjectionFlag(page.number, kind, excerpt) for kind in kinds]
    return flags


# An extracted item whose words are an instruction line is dropped (see drop_injected_items).
MIN_OVERLAP_CHARS = 12


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def drop_injected_items(
    profile: ExtractedProfile, flags: Sequence[InjectionFlag]
) -> ExtractedProfile:
    """Leave out any extracted item whose quote is one of the flagged lines.

    The model is told not to copy such a line as a medicine or a warning, but a line that says
    "stop all medicines" must never reach the Summary, the schedule or the safety rules because
    the model did copy it. The patient is told about the line on the confirmation screen.
    """
    flagged = [s for s in (_squash(flag.excerpt) for flag in flags) if len(s) >= MIN_OVERLAP_CHARS]
    if not flagged:
        return profile

    def is_instruction(item) -> bool:
        quote = _squash(item.source_quote)
        return len(quote) >= MIN_OVERLAP_CHARS and any(
            quote in line or line in quote for line in flagged
        )

    kept = {
        section: [item for item in getattr(profile, section) if not is_instruction(item)]
        for section in SOURCED_SECTIONS
    }
    return profile.model_copy(update=kept)
