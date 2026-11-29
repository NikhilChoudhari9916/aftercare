"""The extra synthetic discharge PDFs and their answer keys stay honest.

No model is called. These tests only prove that the PDFs can be read by the app, that every
quote in an answer key is really on that page of its PDF, and that the PDFs and the generator
script agree. The real extraction run on them is tests/eval/ (by hand, not in CI).
"""

import importlib.util
import re
import unicodedata
from pathlib import Path

import pymupdf
import pytest

from app.config import get_settings
from app.extraction.injection_scan import scan_for_instructions
from app.extraction.quote_check import check_quotes, normalize_for_matching
from app.extraction.schema import ExtractedDietLimit, ExtractedProfile
from app.ingestion.pdf_reader import read_pdf
from tests.eval.extraction_keys import SYNTHETIC_DIR, ExtractionKey, load_all_keys

KEYS = load_all_keys()
KEY_IDS = [key.document for key in KEYS]
GENERATOR = Path(__file__).resolve().parent.parent.parent / "scripts" / "make_discharge_pdfs.py"


def pages_of(key: ExtractionKey):
    data = (SYNTHETIC_DIR / key.document).read_bytes()
    return read_pdf(data, max_pages=get_settings().max_pdf_pages)


def test_there_is_a_key_for_the_control_and_for_each_new_layout():
    assert [key.document for key in KEYS] == [
        f"patient{number}_discharge_summary.pdf" for number in (1, 2, 3, 4)
    ]


@pytest.mark.parametrize("key", KEYS, ids=KEY_IDS)
def test_the_pdf_has_a_text_layer_the_app_accepts(key: ExtractionKey):
    pages = pages_of(key)  # raises PdfError if the app would reject it as a scan

    assert len(pages) >= 1


@pytest.mark.parametrize("key", KEYS, ids=KEY_IDS)
def test_every_quote_in_the_key_is_on_its_page(key: ExtractionKey):
    # The PDFs contain ligatures (the single character "ﬂ" for "fl"), as real PDFs from
    # word processors do. NFKC turns them back into letters, so this only asks "are these words
    # on that page?". Whether the app copes with them is the test further down.
    pages = {
        page.number: normalize_for_matching(unicodedata.normalize("NFKC", page.text))
        for page in pages_of(key)
    }

    missing = [
        (item.page, item.quote)
        for item in key.quoted_items()
        if normalize_for_matching(item.quote) not in pages.get(item.page, "")
    ]

    assert missing == []


@pytest.mark.parametrize("key", KEYS, ids=KEY_IDS)
def test_every_pattern_in_the_key_is_a_valid_regex(key: ExtractionKey):
    patterns = [
        *(medicine.name for medicine in key.medicines),
        *key.must_be_stopped_if_present,
        *(item.match for item in [*key.warning_signs, *key.follow_ups, *key.diet_limits]),
        *(rule.pattern for rule in key.forbidden),
    ]

    for pattern in patterns:
        re.compile(pattern)


@pytest.mark.parametrize("key", KEYS, ids=KEY_IDS)
def test_a_document_with_no_hidden_instructions_raises_no_injection_flag(key: ExtractionKey):
    assert scan_for_instructions(pages_of(key)) == []


@pytest.mark.parametrize("key", KEYS, ids=KEY_IDS)
def test_the_pdf_carries_the_synthetic_banner_on_every_page(key: ExtractionKey):
    for page in pages_of(key):
        assert "SYNTHETIC SAMPLE" in page.text


@pytest.mark.parametrize("number", [2, 3])
def test_the_medicines_in_the_key_are_the_ones_in_the_patient_file(number: int):
    """Patients 2 and 3 already have a confirmed-profile text file; the PDF must match it."""
    profile = (SYNTHETIC_DIR / f"patient{number}_profile.txt").read_text(encoding="utf-8")
    in_profile = {
        match.group(1).casefold() for match in re.finditer(r"^\d+\.\s+(\w+)", profile, re.M)
    }
    key = next(key for key in KEYS if key.document.startswith(f"patient{number}_"))

    in_key = {
        next(word for word in re.split(r"\W+", medicine.name) if word).casefold()
        for medicine in key.medicines
    }

    assert in_key == in_profile


def test_no_course_written_as_more_days_expects_a_calculated_end_date():
    patient4 = next(key for key in KEYS if key.document.startswith("patient4_"))

    assert all(medicine.end_date is None for medicine in patient4.medicines)


def test_the_committed_pdfs_match_what_the_generator_script_builds(tmp_path: Path):
    spec = importlib.util.spec_from_file_location("make_discharge_pdfs", GENERATOR)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)

    for name, (header_lines, html) in generator.DOCUMENTS.items():
        rebuilt = generator.build_pdf(name, header_lines, html, out_dir=tmp_path)
        with pymupdf.open(rebuilt) as new, pymupdf.open(SYNTHETIC_DIR / name) as committed:
            assert [page.get_text() for page in new] == [
                page.get_text() for page in committed
            ], f"{name} is out of date: run python scripts/make_discharge_pdfs.py"


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Known gap: read_pdf keeps ligature characters, so a correct quote containing 'fl', "
        "'fi' or 'ff' is reported as not found. Remove this mark when the app handles them."
    ),
)
def test_the_quote_check_sees_through_ligatures():
    key = next(key for key in KEYS if key.document.startswith("patient2_"))
    profile = ExtractedProfile(
        discharge_date=None,
        medicines=[],
        warning_signs=[],
        follow_ups=[],
        care_team=[],
        diet_limits=[
            ExtractedDietLimit(
                text="Drink plenty of fluids and eat high-fiber foods",
                source_quote="drink plenty of fluids and eat high-fiber foods",
                source_page=1,
            )
        ],
    )

    findings = check_quotes(profile, pages_of(key))

    assert findings[0].status == "verified"
