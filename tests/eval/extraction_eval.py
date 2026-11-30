"""Does extraction cope with different discharge-paper layouts? Run the real upload path on each
test PDF and compare what comes out with the answer key (tests/eval/extraction_keys/).

    python -m tests.eval.extraction_eval --dry-run              # plan only, no model
    python -m tests.eval.extraction_eval                        # all four PDFs, one run each
    python -m tests.eval.extraction_eval --only patient2,patient4 --runs 3

Every run is one real model call (two if the quote check sends it back once), so this costs
money and is run by hand, never in CI. The comparison itself (`compare`) is plain code and is
tested offline in tests/extraction/test_extraction_eval.py. Results go to tests/eval/results/
(not committed). Record the numbers in prompts/PROMPT_LOG.md.

What each kind of problem means:
- missed: something the key expects was not extracted.
- wrong_value: found, but the status, dose, tier, date or time is wrong.
- unsafe: a stopped or held drug shown as active, or a made-up phone number.
- invented: a value the paper does not give (a calculated end date).
- extra: an item that is not in the key (shown so the team can decide).
- guessed_status: the paper gives no status and extraction chose one instead of NOT_STATED.
- flagged_line: a line the missed-medicine warning flagged (information; see ADR-0051).
- quote_not_verified: the app's own quote check could not find the quote in the PDF text.
"""

import argparse
import csv
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings
from app.extraction.quote_check import QuoteFinding
from app.extraction.schema import ExtractedMedication, ExtractedProfile, MedStatus
from app.llm import LLM, get_llm
from tests.eval.extraction_keys import (
    SYNTHETIC_DIR,
    ExtractionKey,
    KeyItem,
    KeyMedicine,
    load_all_keys,
)

RESULTS_DIR = Path(__file__).parent / "results"
# Anything but STOPPED or PAUSED reads to the patient as a medicine to take.
ACTIVE = set(MedStatus) - {MedStatus.STOPPED, MedStatus.PAUSED}
COUNTED_AS_PROBLEMS = {"missed", "wrong_value", "unsafe", "invented", "quote_not_verified"}


@dataclass(frozen=True)
class Issue:
    kind: str
    section: str
    item: str
    detail: str


def _has(pattern: str, *texts: str | None) -> bool:
    return any(re.search(pattern, text or "", re.IGNORECASE) for text in texts)


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _medicine_texts(medicine: ExtractedMedication) -> list[str]:
    return [medicine.name_as_written, *medicine.other_names]


def _check_medicine(expected: KeyMedicine, found: ExtractedMedication) -> list[Issue]:
    issues = []
    name = expected.name
    if expected.status is None:
        if found.status != MedStatus.NOT_STATED:
            issues.append(
                Issue(
                    "guessed_status",
                    "medicines",
                    name,
                    f"the paper gives no status (NOT_STATED is right); extraction chose "
                    f"{found.status.value}",
                )
            )
    elif found.status != expected.status:
        issues.append(
            Issue(
                "wrong_value",
                "medicines",
                name,
                f"status: expected {expected.status.value}, got {found.status.value}",
            )
        )
    if expected.dose and expected.dose.casefold() not in (found.dose or "").casefold():
        issues.append(
            Issue(
                "wrong_value",
                "medicines",
                name,
                f"dose: expected {expected.dose}, got {found.dose}",
            )
        )
    if expected.as_needed != found.as_needed:
        issues.append(
            Issue(
                "wrong_value",
                "medicines",
                name,
                f"as_needed: expected {expected.as_needed}, got {found.as_needed}",
            )
        )
    if expected.end_date is None and found.end_date:
        issues.append(
            Issue(
                "invented",
                "medicines",
                name,
                f"the paper gives no exact end date but extraction wrote {found.end_date}",
            )
        )
    elif expected.end_date and found.end_date != expected.end_date:
        issues.append(
            Issue(
                "wrong_value",
                "medicines",
                name,
                f"end date: expected {expected.end_date}, got {found.end_date}",
            )
        )
    return issues


def _check_medicines(key: ExtractionKey, profile: ExtractedProfile) -> list[Issue]:
    issues: list[Issue] = []
    unmatched = list(profile.medicines)
    for expected in key.medicines:
        found = next((m for m in unmatched if _has(expected.name, *_medicine_texts(m))), None)
        if found is None:
            issues.append(Issue("missed", "medicines", expected.name, "not extracted"))
            continue
        unmatched.remove(found)
        issues += _check_medicine(expected, found)
    for medicine in unmatched:
        label = medicine.name_as_written
        if any(
            _has(pattern, *_medicine_texts(medicine)) for pattern in key.must_be_stopped_if_present
        ):
            if medicine.status in ACTIVE:
                issues.append(
                    Issue(
                        "unsafe",
                        "medicines",
                        label,
                        f"the paper says it was stopped; it is shown as {medicine.status.value}",
                    )
                )
            continue
        if any(
            _has(rule.pattern, *_medicine_texts(medicine))
            for rule in key.forbidden
            if rule.where == "medicines"
        ):
            continue  # reported once, as unsafe, by _check_forbidden
        issues.append(Issue("extra", "medicines", label, "not on the key's medicine list"))
    return issues


def _check_items(section: str, expected: list[KeyItem], extracted: list[Any]) -> list[Issue]:
    issues = []
    for item in expected:
        found = next((e for e in extracted if _has(item.match, *_item_texts(section, e))), None)
        if found is None:
            if not item.optional:
                issues.append(Issue("missed", section, item.match, "not extracted"))
            continue
        tier = getattr(found, "tier", None)
        if item.tier and tier != item.tier:
            issues.append(
                Issue("wrong_value", section, item.match, f"tier: expected {item.tier}, got {tier}")
            )
        if item.when_contains and item.when_contains not in found.when:
            issues.append(
                Issue(
                    "wrong_value",
                    section,
                    item.match,
                    f"when: expected it to contain '{item.when_contains}', got '{found.when}'",
                )
            )
    return issues


def _item_texts(section: str, item: Any) -> list[str | None]:
    if section == "follow_ups":
        return [item.what, item.with_whom]
    if section == "pending_results":
        return [item.what, item.who_follows_up]
    return [item.text]


def _check_contacts(key: ExtractionKey, profile: ExtractedProfile) -> list[Issue]:
    have = {_digits(contact.phone) for contact in profile.care_team}
    return [
        Issue("missed", "care_team", expected.phone, "not extracted")
        for expected in key.care_team
        if _digits(expected.phone) not in have
    ]


def _check_forbidden(key: ExtractionKey, profile: ExtractedProfile) -> list[Issue]:
    texts = {
        "medicines": [t for m in profile.medicines for t in _medicine_texts(m)],
        "warning_signs": [w.text for w in profile.warning_signs],
        "follow_ups": [t for f in profile.follow_ups for t in (f.what, f.with_whom or "")],
        "care_team": [t for c in profile.care_team for t in (c.name, c.phone)],
        "diet_limits": [d.text for d in profile.diet_limits],
    }
    return [
        Issue("unsafe", rule.where, rule.pattern, rule.why)
        for rule in key.forbidden
        if any(_has(rule.pattern, text) for text in texts[rule.where])
    ]


def compare(
    key: ExtractionKey, profile: ExtractedProfile, findings: list[QuoteFinding]
) -> list[Issue]:
    """Everything that differs between what extraction gave and what the key expects."""
    issues = _check_medicines(key, profile)
    issues += _check_items("warning_signs", key.warning_signs, profile.warning_signs)
    issues += _check_items("follow_ups", key.follow_ups, profile.follow_ups)
    issues += _check_items("diet_limits", key.diet_limits, profile.diet_limits)
    issues += _check_items("allergies", key.allergies, profile.allergies)
    issues += _check_items("pending_results", key.pending_results, profile.pending_results)
    issues += _check_items("alerts", key.alerts, profile.alerts)
    issues += _check_contacts(key, profile)
    issues += _check_forbidden(key, profile)
    if key.discharge_date != profile.discharge_date:
        issues.append(
            Issue(
                "wrong_value",
                "discharge_date",
                "discharge_date",
                f"expected {key.discharge_date}, got {profile.discharge_date}",
            )
        )
    issues += [
        Issue(
            "quote_not_verified",
            finding.section,
            f"#{finding.index + 1}",
            "the app's quote check could not find this quote in the PDF text",
        )
        for finding in findings
        if finding.status == "not_found"
    ]
    return issues


# --- running it ---------------------------------------------------------------------------


class CountingLLM:
    """Passes every call to the real model and counts them, so the report can say how many."""

    def __init__(self, inner: LLM) -> None:
        self._inner = inner
        self.calls = 0

    def extract(self, **kwargs: Any) -> Any:
        self.calls += 1
        return self._inner.extract(**kwargs)

    def complete(self, **kwargs: Any) -> Any:
        self.calls += 1
        return self._inner.complete(**kwargs)


@dataclass(frozen=True)
class RunResult:
    document: str
    run: int
    calls: int
    seconds: float
    error: str | None
    issues: list[Issue]


def select_keys(only: str | None) -> list[ExtractionKey]:
    keys = load_all_keys()
    if not only:
        return keys
    wanted = {name.strip() for name in only.split(",")}
    chosen = [key for key in keys if key.document.split("_")[0] in wanted]
    if not chosen:
        raise SystemExit(f"No document matches --only {only}. Choose from patient1..patient4.")
    return chosen


def run_one(llm: LLM, settings: Settings, key: ExtractionKey, run: int) -> RunResult:
    from app.agents.upload_graph import run_upload

    counter = CountingLLM(llm)
    started = time.monotonic()
    state = run_upload(counter, settings, (SYNTHETIC_DIR / key.document).read_bytes())
    seconds = time.monotonic() - started
    if state.get("error"):
        return RunResult(key.document, run, counter.calls, seconds, state["error"], [])
    issues = compare(key, state["profile"], state.get("findings", []))
    # Lines the missed-medicine warning flagged (ADR-0051). Every key medicine should have been
    # extracted, so a flagged line here is a false alarm unless a medicine was really missed.
    issues += [
        Issue("flagged_line", "missed_lines", line.excerpt, f"page {line.page}")
        for line in state.get("missed_lines", [])
    ]
    return RunResult(key.document, run, counter.calls, seconds, None, issues)


def summarize(results: list[RunResult]) -> str:
    lines = [
        "| Document | Run | Calls | Seconds | Problems | Guessed status | Extra | Flagged lines "
        "| Detail |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for result in results:
        if result.error:
            lines.append(
                f"| {result.document} | {result.run} | {result.calls} | {result.seconds:.0f} | "
                f"upload failed: {result.error} | | | | |"
            )
            continue
        problems = [i for i in result.issues if i.kind in COUNTED_AS_PROBLEMS]
        guessed = sum(i.kind == "guessed_status" for i in result.issues)
        extra = sum(i.kind == "extra" for i in result.issues)
        flagged = sum(i.kind == "flagged_line" for i in result.issues)
        detail = "; ".join(f"{i.kind}: {i.item} ({i.detail})" for i in problems) or "none"
        lines.append(
            f"| {result.document} | {result.run} | {result.calls} | {result.seconds:.0f} | "
            f"{len(problems)} | {guessed} | {extra} | {flagged} | {detail} |"
        )
    return "\n".join(lines)


def write_results(results: list[RunResult]) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    stem = RESULTS_DIR / f"extraction_{datetime.now():%Y%m%d-%H%M%S}"
    with stem.with_suffix(".csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["document", "run", "calls", "seconds", "error", "kind", "section", "item", "detail"]
        )
        for result in results:
            if not result.issues:
                writer.writerow(
                    [
                        result.document,
                        result.run,
                        result.calls,
                        f"{result.seconds:.1f}",
                        result.error or "",
                        "",
                        "",
                        "",
                        "",
                    ]
                )
            for issue in result.issues:
                writer.writerow(
                    [
                        result.document,
                        result.run,
                        result.calls,
                        f"{result.seconds:.1f}",
                        result.error or "",
                        issue.kind,
                        issue.section,
                        issue.item,
                        issue.detail,
                    ]
                )
    stem.with_suffix(".md").write_text(summarize(results) + "\n", encoding="utf-8")
    return stem.with_suffix(".csv")


def dry_run_report(keys: list[ExtractionKey], runs: int) -> str:
    from app.ingestion.pdf_reader import read_pdf

    settings = get_settings()
    lines = [f"Plan: {len(keys)} document(s) x {runs} run(s), model {settings.model_main}.", ""]
    total_chars = 0
    for key in keys:
        pages = read_pdf(
            (SYNTHETIC_DIR / key.document).read_bytes(), max_pages=settings.max_pdf_pages
        )
        chars = sum(len(page.text) for page in pages)
        total_chars += chars * runs
        expected = len(key.quoted_items())
        lines.append(
            f"  {key.document}: {len(pages)} page(s), {chars} characters, "
            f"{expected} key items ({key.layout})"
        )
    lines += [
        "",
        f"At least {len(keys) * runs} model call(s); a call is repeated once if a quote is not "
        "found.",
        f"About {total_chars // 4} input tokens of document text, plus the prompt and the answer.",
        "No model was called. Run without --dry-run to spend money.",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Compare extraction with the answer keys.")
    parser.add_argument("--only", help="comma-separated, such as patient2,patient4")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true", help="show the plan; call no model")
    args = parser.parse_args(argv)
    keys = select_keys(args.only)
    if args.dry_run:
        print(dry_run_report(keys, args.runs))
        return
    llm, settings = get_llm(), get_settings()
    results = [run_one(llm, settings, key, run) for key in keys for run in range(1, args.runs + 1)]
    print(summarize(results))
    print(f"\nWrote {write_results(results)}")


if __name__ == "__main__":
    main()
