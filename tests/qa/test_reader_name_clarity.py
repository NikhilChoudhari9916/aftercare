import pytest

from app.qa.validators import Check, preferred_reader_name, validate_answer
from app.safety.rules import Tier
from tests.auth.helpers import make_settings
from tests.eval.profiles import PROFILES

SOURCE = "Start metoprolol succinate ER (TOPROL XL) 25 mg once daily in the evening."


def check(name, *, body=None, preferred=True, max_words=45):
    text = (
        body
        or f"{name}, your papers list metoprolol succinate ER (Toprol XL) "
        "at 25 mg, once daily in the evening. [D1]"
    )
    question = f"My preferred name is {name}. What dose is listed?"
    return validate_answer(
        text,
        tier=Tier.GENERAL,
        profile=PROFILES["P1"],
        retrieved={"D1": SOURCE},
        settings=make_settings(max_answer_words=max_words),
        reader_name=preferred_reader_name(question) if preferred else None,
    )


def test_the_recorded_name_grade_penalty_is_removed_without_rewriting_the_answer():
    assert Check.TOO_HARD.value in check("Lakshmi", preferred=False).checks
    assert check("Alex").passed
    assert check("Lakshmi").passed


@pytest.mark.parametrize("name", ["Alex", "Lakshmi"])
def test_a_greeting_does_not_bypass_medical_or_citation_checks(name):
    assert (
        Check.MEDICINE_ADVICE.value
        in check(name, body=f"{name}, you should double your metoprolol dose. [D1]").checks
    )
    assert (
        Check.UNCITED_FACT.value
        in check(name, body=f"{name}, metoprolol is 25 mg each evening.").checks
    )
    assert Check.TOO_LONG.value in check(name, max_words=5).checks


def test_an_unknown_or_embedded_name_is_not_removed_from_the_grade_calculation():
    assert preferred_reader_name("I use she/her pronouns. What dose is listed?") is None
    assert preferred_reader_name("My preferred name is 25 mg. What dose?") is None
    assert Check.TOO_HARD.value in check("Lakshmi", preferred=False).checks
