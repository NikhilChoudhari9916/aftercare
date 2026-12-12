"""The diet agent's facts (ADR-0073): the sourced guidance list and the cautions code works out
for one patient from their confirmed papers. The agent decides what to suggest from these."""

from app.diet.guidance import (
    DIET_NOTE,
    FALLBACK_ASK_FIRST,
    FALLBACK_INCLUDE,
    PAPER_LIMITS_LEAD,
    build_guidance,
    diet_footer,
    diet_list_reply,
)
from app.extraction.schema import ExtractedAllergy, ExtractedDietLimit
from tests.summary.helpers import confirmed


def limit(text: str) -> ExtractedDietLimit:
    return ExtractedDietLimit(text=text, source_quote=text, source_page=1)


def allergy(text: str) -> ExtractedAllergy:
    return ExtractedAllergy(text=text, source_quote=text, source_page=1)


def plain(**changes):
    """A patient with no medicines, limits or allergies unless a test gives some."""
    return confirmed(**{"medicines": [], "diet_limits": [], "allergies": [], **changes})


def cautions_by_kind(profile) -> dict[str, list]:
    found: dict[str, list] = {}
    for caution in build_guidance(profile).cautions:
        found.setdefault(caution.kind, []).append(caution)
    return found


def test_every_item_has_a_name_a_source_and_a_link():
    guidance = build_guidance(plain())

    assert len(guidance.items) == 11
    for item in guidance.items:
        assert item.name and item.text and item.why
        assert item.source_name and item.source_url.startswith("https://")


def test_a_patient_with_nothing_in_their_papers_gets_no_caution():
    assert build_guidance(plain()).cautions == []


def test_lisinopril_and_potassium_pills_give_one_medicine_caution_naming_both():
    profile = confirmed(diet_limits=[], allergies=[])  # patient 1's medicines

    [caution] = build_guidance(profile).cautions

    assert caution.kind == "medicine"
    assert "potassium chloride ER and lisinopril" in caution.text
    assert "salt substitutes" in caution.text
    assert "raise" not in caution.text  # the answer checks refuse it next to a medicine
    assert caution.foods == ["leafy_greens", "beans", "dairy", "nuts"]
    # The passage names its foods, so a claim about them can be checked against it alone.
    assert "Foods high in potassium include: leafy greens; beans, peas and lentils" in caution.text


def test_an_allergy_in_the_papers_is_quoted_and_concerns_the_foods_that_may_contain_it():
    [caution] = build_guidance(plain(allergies=[allergy("Peanuts (hives)")])).cautions

    assert caution.kind == "allergy"
    assert "“Peanuts (hives)”" in caution.text
    assert caution.foods == ["nuts"]


def test_a_paper_limit_concerns_its_foods_and_one_limit_matching_two_rules_is_one_caution():
    profile = plain(diet_limits=[limit("Renal diet: limit phosphorus and protein.")])

    [caution] = build_guidance(profile).cautions

    assert caution.kind == "paper_limit"
    assert "“Renal diet: limit phosphorus and protein.”" in caution.text
    # Phosphorus and protein foods together, each once.
    assert set(caution.foods) == {"beans", "whole_grains", "dairy", "nuts", "lean_protein"}
    assert len(caution.foods) == len(set(caution.foods))


def test_a_special_diet_concerns_every_food():
    profile = plain(diet_limits=[limit("Clear liquid diet until seen in clinic.")])

    by_kind = cautions_by_kind(profile)

    assert len(by_kind["special_diet"][0].foods) == 11


def test_a_caution_never_says_what_condition_the_patient_has():
    profile = confirmed(allergies=[allergy("Shellfish")])

    for caution in build_guidance(profile).cautions:
        assert "you have" not in caution.text.casefold()


def test_the_code_written_list_puts_every_concerned_food_under_ask_first():
    reply = diet_list_reply(plain(allergies=[allergy("Peanuts (hives)")]))

    include, ask_first = reply.split(FALLBACK_ASK_FIRST)
    assert FALLBACK_INCLUDE in include
    assert "Unsalted nuts" not in include
    assert "- Unsalted nuts and seeds. Your papers list an allergy: “Peanuts (hives)”" in ask_first


def test_the_footer_quotes_the_papers_limits_first_then_the_note():
    footer = diet_footer(plain(diet_limits=[limit("Limit sodium to 2,000 mg a day.")]))

    assert footer.startswith(f"{PAPER_LIMITS_LEAD} “Limit sodium to 2,000 mg a day.”")
    assert footer.endswith(DIET_NOTE)
    assert diet_footer(plain()) == DIET_NOTE


def test_the_code_written_list_gives_each_caution_once_with_all_its_foods():
    # Patient 1: lisinopril and potassium pills concern four foods, which share one line.
    reply = diet_list_reply(confirmed(diet_limits=[], allergies=[]))

    _, ask_first = reply.split(FALLBACK_ASK_FIRST)
    assert ask_first.count("Your medicine list includes") == 1
    assert (
        "- Leafy greens, beans, peas and lentils, low-fat dairy and unsalted nuts and seeds. "
        "Your medicine list includes potassium chloride ER and lisinopril."
    ) in ask_first


def test_a_weighing_instruction_is_not_quoted_as_a_food_limit():
    profile = plain(
        diet_limits=[limit("Limit fluids to 2 liters a day."), limit("Weigh every morning.")]
    )

    footer = diet_footer(profile)

    assert "“Limit fluids to 2 liters a day.”" in footer and "Weigh every morning" not in footer
