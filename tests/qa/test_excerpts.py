"""The last gate's condition-word check accepts the meaning of the papers' own abbreviations."""

from app.qa.excerpts import new_condition_terms, with_abbreviation_meanings


def test_an_abbreviation_in_the_papers_backs_its_spelled_out_meaning_only():
    passages = "Pt p/w 3d worsening SOB, productive cough, wheeze."

    assert new_condition_terms("You had shortness of breath.", passages) == ["breath"]
    widened = with_abbreviation_meanings(passages)
    assert new_condition_terms("You had shortness of breath.", widened) == []
    assert new_condition_terms("You had chest pain.", widened) == ["pain"]
