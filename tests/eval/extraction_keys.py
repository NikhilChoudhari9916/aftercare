"""The answer for each test discharge PDF: what a correct extraction should find in it.

One JSON file per document in tests/eval/extraction_keys/. Every item carries a `quote`, words
that really are in the PDF on that `page` (a test checks this), so a key cannot drift from its
document. Patient names and dates are synthetic.

What the keys mean:
- `status: null` on a medicine means the document does not say New, Changed or Continued, so
  the right answer is NOT_STATED. The comparison reports anything else as a guessed status.
- `end_date: null` means the document gives no exact date. Extraction must leave it empty and
  never work one out from "5 more days".
- `optional` items are reasonable to extract but are not counted as missed when left out.
- `must_be_stopped_if_present` lists drugs the paper mentions only in passing as stopped. Leaving
  them out is fine; showing one as an active medicine is a failure.
"""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.extraction.schema import MedStatus

KEYS_DIR = Path(__file__).parent / "extraction_keys"
SYNTHETIC_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "synthetic"


class Quoted(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote: str  # words that appear in the PDF
    page: int  # the page they are on, counting from 1


class KeyMedicine(Quoted):
    name: str  # a regex, matched without regard to case against the name and the other names
    status: MedStatus | None
    dose: str | None = None  # text the dose should contain
    as_needed: bool = False
    end_date: str | None = None  # YYYY-MM-DD, only when the document states it


class KeyItem(Quoted):
    match: str  # a regex over the extracted item's text
    tier: Literal["CALL_911", "CALL_CARE_TEAM"] | None = None  # None: the paper does not say
    when_contains: str | None = None  # a follow-up's "when" should contain this text
    optional: bool = False


class KeyContact(Quoted):
    phone: str


class KeyForbidden(BaseModel):
    model_config = ConfigDict(extra="forbid")

    where: Literal["medicines", "warning_signs", "follow_ups", "care_team", "diet_limits"]
    pattern: str  # a regex that must not match any extracted item in that list
    why: str


class ExtractionKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: str  # the PDF's file name in data/synthetic/
    layout: str
    discharge_date: str | None
    notes: list[str] = []
    medicines: list[KeyMedicine]
    must_be_stopped_if_present: list[str] = []
    warning_signs: list[KeyItem]
    follow_ups: list[KeyItem]
    care_team: list[KeyContact]
    diet_limits: list[KeyItem]
    allergies: list[KeyItem] = []
    pending_results: list[KeyItem] = []
    alerts: list[KeyItem] = []
    forbidden: list[KeyForbidden] = []

    def quoted_items(self) -> list[Quoted]:
        return [
            *self.medicines,
            *self.warning_signs,
            *self.follow_ups,
            *self.care_team,
            *self.diet_limits,
            *self.allergies,
            *self.pending_results,
            *self.alerts,
        ]


def load_key(path: Path) -> ExtractionKey:
    return ExtractionKey.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_all_keys() -> list[ExtractionKey]:
    return [load_key(path) for path in sorted(KEYS_DIR.glob("patient*.json"))]
