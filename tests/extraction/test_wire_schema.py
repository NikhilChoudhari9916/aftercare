"""The schema the model fills is kept small, and turned into the profile without loss.

The model service refused a schema with a separate list for allergies, pending results and
special notes: "the compiled grammar is too large". The first real run found it, because unit
tests use a fake model. So the model fills one `notes` list and `to_profile` splits it
(ADR-0050). These tests keep that shape and prove the conversion loses nothing.
"""

from app.extraction.schema import (
    ExtractedAlert,
    ExtractedAllergy,
    ExtractedPendingResult,
    ExtractedProfile,
    ExtractionResult,
    from_profile,
    to_profile,
)
from tests.samples import patient1_profile

# Known good with the real model service: 7 object and enum types. It refused 10.
MAX_SCHEMA_TYPES = 8


def profile_with_notes() -> ExtractedProfile:
    return patient1_profile().model_copy(
        update={
            "allergies": [
                ExtractedAllergy(
                    text="Penicillin: rash", source_quote="Penicillin: rash", source_page=1
                ),
                ExtractedAllergy(text="Latex", source_quote="Latex allergy", source_page=1),
            ],
            "pending_results": [
                ExtractedPendingResult(
                    what="Sputum culture",
                    who_follows_up="the clinic will call",
                    source_quote="Sputum cx pending",
                    source_page=2,
                ),
                ExtractedPendingResult(
                    what="Lipid panel",
                    who_follows_up=None,
                    source_quote="Lipid pending",
                    source_page=2,
                ),
            ],
            "alerts": [
                ExtractedAlert(text="Fall risk", source_quote="Fall risk", source_page=1),
            ],
        }
    )


def test_the_schema_the_model_fills_stays_small_enough_for_the_model_service():
    definitions = ExtractionResult.model_json_schema()["$defs"]

    assert len(definitions) <= MAX_SCHEMA_TYPES, sorted(definitions)


def test_the_model_fills_one_notes_list_not_one_list_for_each_kind():
    fields = set(ExtractionResult.model_fields)

    assert "notes" in fields
    assert not {"allergies", "pending_results", "alerts"} & fields


def test_converting_to_the_model_shape_and_back_loses_nothing():
    for profile in (patient1_profile(), profile_with_notes()):
        assert to_profile(from_profile(profile)) == profile


def test_each_kind_of_note_lands_in_its_own_list_in_order():
    profile = to_profile(from_profile(profile_with_notes()))

    assert [a.text for a in profile.allergies] == ["Penicillin: rash", "Latex"]
    assert [(p.what, p.who_follows_up) for p in profile.pending_results] == [
        ("Sputum culture", "the clinic will call"),
        ("Lipid panel", None),
    ]
    assert [a.text for a in profile.alerts] == ["Fall risk"]


def test_a_quote_and_page_travel_with_each_note():
    profile = to_profile(from_profile(profile_with_notes()))

    assert (profile.pending_results[0].source_quote, profile.pending_results[0].source_page) == (
        "Sputum cx pending",
        2,
    )
