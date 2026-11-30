"""The warning about lines with a dose that were not extracted (ADR-0051). No model is called.

The main proof uses the four test PDFs, where the right answer is known. Take a flawless
extraction, remove one medicine at a time, and the line for that medicine must be flagged. With
nothing removed, nothing may be flagged.
"""

import importlib.util
import logging
from pathlib import Path

import pytest

from app.agents.upload_graph import run_upload
from app.config import get_settings
from app.extraction.missed_lines import (
    DOSE,
    EXCERPT_CHARS,
    MAX_LINES,
    MissedLine,
    find_missed_lines,
    read_units,
)
from app.extraction.schema import ExtractedMedication, ExtractedProfile, MedStatus
from tests.eval.extraction_keys import SYNTHETIC_DIR, ExtractionKey, load_all_keys
from tests.extraction.test_extraction_eval import perfect_profile
from tests.fakes import FakeLLM

KEYS = load_all_keys()
GENERATOR = Path(__file__).resolve().parent.parent.parent / "scripts" / "make_discharge_pdfs.py"
LEAVE_ONE_OUT = [
    pytest.param(key, index, id=f"{key.document[:8]}-{medicine.name}")
    for key in KEYS
    for index, medicine in enumerate(key.medicines)
]


def pdf_bytes(key: ExtractionKey) -> bytes:
    return (SYNTHETIC_DIR / key.document).read_bytes()


def pdf_from_html(tmp_path: Path, html: str) -> bytes:
    """A real PDF with a bold heading and text, built with the same writer as the test PDFs."""
    spec = importlib.util.spec_from_file_location("make_discharge_pdfs", GENERATOR)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    return generator.build_pdf("made.pdf", ["header"], html, out_dir=tmp_path).read_bytes()


def drug(name: str) -> ExtractedMedication:
    return ExtractedMedication(
        name_as_written=name,
        other_names=[],
        dose="10 mg",
        frequency=None,
        timing=None,
        status=MedStatus.CONTINUED,
        as_needed=False,
        change_note=None,
        end_date=None,
        source_quote=f"{name} 10 mg",
        source_page=1,
    )


def profile_with(*names: str) -> ExtractedProfile:
    empty = {
        k: []
        for k in (
            "warning_signs",
            "follow_ups",
            "care_team",
            "diet_limits",
            "allergies",
            "pending_results",
            "alerts",
        )
    }
    return ExtractedProfile(discharge_date=None, medicines=[drug(n) for n in names], **empty)


# --- the four test PDFs ---


@pytest.mark.parametrize("key", KEYS, ids=[k.document[:8] for k in KEYS])
def test_a_flawless_extraction_raises_no_warning(key: ExtractionKey):
    assert find_missed_lines(pdf_bytes(key), perfect_profile(key)) == []


@pytest.mark.parametrize(("key", "index"), LEAVE_ONE_OUT)
def test_a_medicine_left_out_of_the_extraction_is_flagged(key: ExtractionKey, index: int):
    profile = perfect_profile(key)
    left_out = profile.medicines[index]
    without = profile.model_copy(
        update={"medicines": [m for i, m in enumerate(profile.medicines) if i != index]}
    )

    lines = find_missed_lines(pdf_bytes(key), without)

    word = left_out.name_as_written.lower()[:6]
    assert any(word in line.excerpt.lower() for line in lines), (word, lines)


# --- what counts as a dose ---


@pytest.mark.parametrize(
    "text",
    ["40 mg", "40mg", "0.5 mg", "1,000 mg", "20 mEq", "2 puffs", "90 mcg", "5 mL", "10 units"],
)
def test_these_are_doses(text: str):
    assert DOSE.search(f"Take {text} daily")


@pytest.mark.parametrize(
    "text",
    ["110 and 180 mg/dL", "weighs 80 kg", "drink 2 liters", "on 10/12/2026", "call (555) 010-0142"],
)
def test_these_are_not_doses(text: str):
    assert not DOSE.search(text)


# --- reading the papers ---


def test_a_table_row_is_one_unit_so_its_lines_are_judged_together():
    key = KEYS[0]  # Patient 1's medicine table
    rows = [
        u for u in read_units(pdf_bytes(key)) if u.is_table_row and "furosemide" in u.text.lower()
    ]

    assert len(rows) == 1
    assert "Sig: 40 mg PO QAM" in rows[0].text and "Take 1 tablet (40 mg)" in rows[0].text


def test_one_sentence_naming_two_medicines_still_flags_the_one_that_is_missing(tmp_path: Path):
    data = pdf_from_html(tmp_path, "<p>Stop meloxicam 15 mg while taking rivaroxaban 10 mg.</p>")

    assert find_missed_lines(data, profile_with("rivaroxaban")) == [
        MissedLine(page=1, excerpt="Stop meloxicam 15 mg while taking rivaroxaban 10 mg.")
    ]
    assert find_missed_lines(data, profile_with("rivaroxaban", "meloxicam")) == []


def test_a_brand_name_in_brackets_does_not_hide_the_medicine(tmp_path: Path):
    data = pdf_from_html(tmp_path, "<p>Take docusate sodium (Colace) 100 mg twice a day.</p>")

    assert len(find_missed_lines(data, profile_with("oxycodone"))) == 1
    assert find_missed_lines(data, profile_with("docusate")) == []


def test_a_name_the_papers_give_as_another_name_counts(tmp_path: Path):
    data = pdf_from_html(tmp_path, "<p>Take Colace 100 mg twice a day.</p>")
    colace = drug("docusate").model_copy(update={"other_names": ["Colace"]})
    profile = profile_with("oxycodone").model_copy(update={"medicines": [colace]})

    assert find_missed_lines(data, profile) == []


def test_the_hospital_course_is_skipped_but_the_next_section_is_not(tmp_path: Path):
    data = pdf_from_html(
        tmp_path,
        "<h2>Hospital course</h2><p>He was given ceftriaxone 1 g each day in the hospital.</p>"
        "<h2>Your medicines</h2><p>Take zolpidem 5 mg at night.</p>",
    )

    lines = find_missed_lines(data, profile_with("oxycodone"))

    assert [line.excerpt for line in lines] == ["Take zolpidem 5 mg at night."]


def test_a_diet_limit_with_its_own_item_accounts_for_its_own_line(tmp_path: Path):
    data = pdf_from_html(tmp_path, "<p>Keep sodium under 2,000 mg a day.</p>")

    assert find_missed_lines(data, profile_with("oxycodone")) == []  # "sodium" is not a medicine


def test_a_page_with_no_dose_is_not_searched_for_tables(tmp_path: Path, monkeypatch):
    import pymupdf

    searched: list[int] = []
    real = pymupdf.Page.find_tables

    def counting(self, *args, **kwargs):
        searched.append(1)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(pymupdf.Page, "find_tables", counting)
    data = pdf_from_html(tmp_path, "<p>Rest and drink plenty of water.</p>")

    assert find_missed_lines(data, profile_with("oxycodone")) == []
    assert searched == []  # finding tables is slow, and this page has no dose


# --- limits ---


def test_at_most_ten_lines_are_shown(tmp_path: Path):
    html = "".join(f"<p>Take medicine{n}x 5 mg daily.</p>" for n in range(15))

    lines = find_missed_lines(pdf_from_html(tmp_path, html), profile_with("oxycodone"))

    assert len(lines) == MAX_LINES


def test_a_long_line_is_cut_at_a_word(tmp_path: Path):
    html = "<p>Take zolpidem 5 mg " + "and rest well " * 40 + "</p>"

    (line,) = find_missed_lines(pdf_from_html(tmp_path, html), profile_with("oxycodone"))

    assert len(line.excerpt) <= EXCERPT_CHARS + 2 and line.excerpt.endswith("…")


# --- in the upload ---


def test_the_upload_carries_the_warning_for_a_medicine_the_model_left_out():
    key = KEYS[0]
    profile = perfect_profile(key)
    without = profile.model_copy(update={"medicines": profile.medicines[1:]})  # no furosemide
    llm = FakeLLM()
    llm.queue_extraction(without)

    state = run_upload(llm, get_settings(), pdf_bytes(key))

    assert any("furosemide" in line.excerpt.lower() for line in state["missed_lines"])


def test_a_failure_in_the_check_never_fails_the_upload(monkeypatch, caplog):
    key = KEYS[0]
    llm = FakeLLM()
    llm.queue_extraction(perfect_profile(key))

    def broken(*args, **kwargs):
        raise RuntimeError("table finder failed")

    monkeypatch.setattr("app.agents.upload_graph.find_missed_lines", broken)
    with caplog.at_level(logging.ERROR):
        state = run_upload(llm, get_settings(), pdf_bytes(key))

    assert state.get("error") is None and state["missed_lines"] == []
    assert state["profile"].medicines  # the extraction is still there
    assert any("missed medicine lines failed" in record.getMessage() for record in caplog.records)
