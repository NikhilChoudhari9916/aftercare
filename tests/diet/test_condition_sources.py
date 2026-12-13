"""Official diet advice for the condition the papers name (owner's request, 2026-12-12).

No test reaches the internet: every fetch is a fake that records the URL it was asked for."""

import httpx
import pytest

from app.diet import condition_sources
from app.diet.checks import diet_failures, release_diet
from app.diet.condition_sources import (
    allowed,
    diet_sentences,
    page_title,
    read_condition_diet,
)
from app.diet.guidance import DIET_NOTE, WEB_NOTE, build_guidance, diet_footer
from app.extraction.schema import ExtractedAllergy
from app.qa.sources import SourceBook
from tests.summary.helpers import confirmed

PAGE = """<html><head><title>Living With COPD | NHLBI, NIH</title><script>eat()</script></head>
<body><nav>Skip to main content. Healthy foods menu.</nav>
<p>Your doctor may suggest eating smaller meals more often throughout the day.</p>
<p>Eating a healthy diet with fresh fruits and vegetables, whole grains, and fish may help.</p>
<p>Learn more about healthy foods and eating plans here.</p>
<p>Quitting smoking is the most important step you can take.</p></body></html>"""


@pytest.fixture(autouse=True)
def empty_cache():
    condition_sources._page_cache.clear()
    yield
    condition_sources._page_cache.clear()


def fake(pages: dict[str, str]):
    seen: list[str] = []

    def fetch(url: str) -> str:
        seen.append(url)
        if url not in pages:
            raise httpx.HTTPError("not found")
        return pages[url]

    return fetch, seen


def test_only_the_pages_sentences_about_food_are_kept_word_for_word():
    assert diet_sentences(PAGE) == [
        "Your doctor may suggest eating smaller meals more often throughout the day.",
        "Eating a healthy diet with fresh fruits and vegetables, whole grains, and fish may help.",
    ]
    assert page_title(PAGE) == "Living With COPD"


def test_a_condition_in_the_papers_words_gets_its_official_pages():
    url = "https://www.nhlbi.nih.gov/health/copd/living-with"
    fetch, seen = fake({url: PAGE})

    result = read_condition_diet("COPD exacerbation", fetch)

    assert result.matched == "COPD" and seen == [url]
    [page] = result.pages
    assert page.url == url and page.title == "Living With COPD"
    assert page.text.startswith("Your doctor may suggest eating smaller meals")


def test_another_condition_uses_the_official_medlineplus_search_and_only_allowed_sites():
    search = condition_sources.MEDLINEPLUS_SEARCH + "Gout+flare"
    found = (
        '<document rank="0" url="https://medlineplus.gov/gout.html"></document>'
        '<document rank="1" url="https://example.com/gout"></document>'
    )
    fetch, seen = fake({search: found, "https://medlineplus.gov/gout.html": PAGE})

    result = read_condition_diet("Gout flare", fetch)

    assert result.matched is None
    assert seen == [search, "https://medlineplus.gov/gout.html"]  # example.com never fetched
    assert [p.url for p in result.pages] == ["https://medlineplus.gov/gout.html"]


def test_a_page_that_cannot_be_read_is_skipped_and_nothing_is_invented():
    fetch, _ = fake({})

    assert read_condition_diet("Heart failure", fetch).pages == []


def test_only_https_pages_on_the_allowed_sites_are_allowed():
    assert allowed("https://www.nhlbi.nih.gov/health/copd/living-with")
    assert allowed("https://medlineplus.gov/copd.html")
    assert not allowed("http://www.nhlbi.nih.gov/health/copd/living-with")
    assert not allowed("https://www.nhlbi.nih.gov.example.com/copd")
    assert not allowed("https://example.com/copd")


# --- [W#] sources and the checks on lines that cite them ---


def book(profile, text):
    sources = SourceBook()
    sources.add_tool_result(
        "read_diet_guidance", {"ok": True, "data": build_guidance(profile).model_dump()}
    )
    page = {"title": "Living With COPD", "url": "https://www.nhlbi.nih.gov/x", "text": text}
    sources.add_tool_result(
        "read_condition_diet",
        {"ok": True, "data": {"condition": "COPD", "matched": "COPD", "pages": [page]}},
    )
    return sources


PLAIN = confirmed(medicines=[], allergies=[], diet_limits=[])
FISH = confirmed(
    medicines=[],
    diet_limits=[],
    allergies=[ExtractedAllergy(text="Fish", source_quote="Fish", source_page=1)],
)
ADVICE = "Eating a healthy diet with fresh fruits and vegetables, whole grains, and fish may help."


def test_an_official_page_is_a_w_source_with_its_title_and_link():
    sources = book(PLAIN, ADVICE)

    assert sources.texts["W1"] == ADVICE
    assert sources.meta["W1"] == {
        "kind": "web",
        "page": None,
        "title": "Living With COPD",
        "url": "https://www.nhlbi.nih.gov/x",
    }


def test_a_line_from_an_official_page_is_released():
    sources = book(PLAIN, ADVICE)
    answer = "- Eat fresh fruits and vegetables and whole grains. [W1]"

    assert diet_failures(answer, sources) == []
    assert release_diet(answer, sources).cited == ["W1"]


def test_an_official_page_naming_an_allergy_food_needs_the_allergy_caution():
    sources = book(FISH, ADVICE)
    caution = next(cid for cid, m in sources.meta.items() if m.get("caution") == "allergy")

    problems = diet_failures("- Eat fish and whole grains. [W1]", sources)
    assert any(caution in p for p in problems)
    line = f"- Ask your care team first about fish, because of your allergy. [W1][{caution}]"
    assert diet_failures(line, sources) == []


def test_a_number_must_come_from_the_page_it_cites():
    sources = book(PLAIN, "Limit sodium to less than 2,300 mg a day.")

    assert diet_failures("- Limit sodium to less than 2,300 mg a day. [W1]", sources) == []
    problems = diet_failures("- Limit sodium to 1,500 mg a day. [W1]", sources)
    assert any("number" in p for p in problems)


def test_a_pages_hedged_limit_line_agrees_with_the_fish_caution_but_eating_it_does_not():
    sources = book(FISH, "You may be asked to limit fish.")
    caution = next(cid for cid, m in sources.meta.items() if m.get("caution") == "allergy")

    assert diet_failures("- You may be asked to limit fish. [W1]", sources) == []
    problems = diet_failures("- Eat fish. [W1]", sources)
    assert any(caution in p for p in problems)


def test_the_footer_names_official_pages_only_when_they_are_cited():
    assert diet_footer(PLAIN, official_pages=True) == WEB_NOTE
    assert diet_footer(PLAIN) == DIET_NOTE
