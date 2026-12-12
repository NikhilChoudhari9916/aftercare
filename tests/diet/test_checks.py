"""Code checks on the diet agent's answer (ADR-0073): the agent decides, these only check."""

from app.diet.checks import diet_failures, release_diet
from app.diet.guidance import build_guidance
from app.extraction.schema import ExtractedAllergy
from app.qa.sources import SourceBook
from tests.summary.helpers import confirmed

PAPER = "Limit sodium to less than 2,000 mg per day."


def book(profile, *, paper: str | None = PAPER, label: str | None = None) -> SourceBook:
    """Sources as the tools would leave them. Items get G1-G11 in list order, then cautions."""
    sources = SourceBook()
    sources.add_tool_result(
        "read_diet_guidance", {"ok": True, "data": build_guidance(profile).model_dump()}
    )
    if paper is not None:
        sources.add_tool_result(
            "search_patient_document",
            {
                "ok": True,
                "data": {
                    "passages": [
                        {
                            "id": "D1",
                            "page": 2,
                            "section": "Diet",
                            "text": paper,
                            "original_document": True,
                        }
                    ]
                },
            },
        )
    if label is not None:
        sources.add_tool_result(
            "search_fda_label",
            {"ok": True, "data": {"found": True, "medicine": "lisinopril", "warnings": label}},
        )
    return sources


def ids(sources: SourceBook) -> dict[str, str]:
    """Item or caution name -> its G#."""
    return {
        (meta.get("item") or f"caution:{meta['caution']}"): cid
        for cid, meta in sources.meta.items()
        if meta["kind"] == "guidance"
    }


PATIENT1 = confirmed(allergies=[])  # lisinopril and potassium pills, a sodium limit
PEANUTS = confirmed(
    medicines=[],
    allergies=[ExtractedAllergy(text="Peanuts (hives)", source_quote="Peanuts", source_page=1)],
)


def good_answer(sources: SourceBook) -> str:
    g = ids(sources)
    return (
        f"Your papers say to limit sodium to less than 2,000 mg per day. [D1]\n"
        f"Foods to include:\n"
        f"- Vegetables of different colours. [{g['vegetables']}]\n"
        f"- Whole grains in place of white bread. [{g['whole_grains']}]\n"
        f"Ask your care team first:\n"
        f"- Leafy greens, beans and salt substitutes, because lisinopril can raise potassium. "
        f"[{g['caution:medicine']}]"
    )


def test_an_answer_that_keeps_every_rule_passes_and_is_released_with_the_papers_evidence():
    sources = book(PATIENT1)
    answer = good_answer(sources)

    assert diet_failures(answer, sources) == []
    released = release_diet(answer, sources)
    assert not released.blocked
    assert [e.id for e in released.evidence] == ["D1"]
    assert "D1" in released.cited and ids(sources)["vegetables"] in released.cited


def test_the_agent_must_read_the_guidance_first():
    sources = SourceBook()

    assert diet_failures("Eat vegetables. [G1]", sources) == [
        "Call read_diet_guidance first, and cite its [G#] items and cautions."
    ]


def test_a_medicine_caution_must_be_mentioned_somewhere():
    sources = book(PATIENT1)
    g = ids(sources)

    problems = diet_failures(f"- Vegetables of different colours. [{g['vegetables']}]", sources)

    assert any(g["caution:medicine"] in p for p in problems)


def test_the_agent_may_keep_potassium_foods_under_include_when_it_mentions_the_caution():
    # The agent reasons about the caution; code only requires that it is mentioned.
    sources = book(PATIENT1)
    g = ids(sources)
    answer = (
        f"- Leafy greens, such as spinach. [{g['leafy_greens']}]\n"
        f"- Ask your care team about salt substitutes, because lisinopril can raise potassium. "
        f"[{g['caution:medicine']}]"
    )

    assert diet_failures(answer, sources) == []


def test_an_allergy_food_suggested_on_its_own_is_refused():
    sources = book(PEANUTS, paper=None)
    g = ids(sources)

    problems = diet_failures(f"- Unsalted nuts, in small amounts. [{g['nuts']}]", sources)

    assert problems and g["caution:allergy"] in problems[0]


def test_an_allergy_food_in_a_line_that_cites_its_caution_passes():
    sources = book(PEANUTS, paper=None)
    g = ids(sources)
    answer = (
        "- Ask your care team first about nuts, because of your peanut allergy. "
        f"[{g['nuts']}][{g['caution:allergy']}]"
    )

    assert diet_failures(answer, sources) == []


def test_general_guidance_never_claims_to_come_from_the_papers():
    sources = book(PATIENT1)
    g = ids(sources)
    answer = (
        f"- Your papers say to eat vegetables. [{g['vegetables']}]\n"
        f"- Ask about potassium. [{g['caution:medicine']}]"
    )

    assert any("says it comes from the papers" in p for p in diet_failures(answer, sources))


def test_general_guidance_gives_no_number():
    sources = book(PATIENT1)
    g = ids(sources)
    answer = (
        f"- Eat 5 servings of vegetables a day. [{g['vegetables']}]\n"
        f"- Ask about potassium. [{g['caution:medicine']}]"
    )

    assert any("number" in p for p in diet_failures(answer, sources))


def test_general_guidance_adds_no_condition_word_its_source_lacks():
    sources = book(PATIENT1)
    g = ids(sources)
    answer = (
        f"- Vegetables help your heart failure. [{g['vegetables']}]\n"
        f"- Ask about potassium. [{g['caution:medicine']}]"
    )

    assert any("condition word" in p for p in diet_failures(answer, sources))


def test_a_label_warning_may_back_a_caution_line():
    warning = "Potassium supplements and potassium-containing salt substitutes can raise potassium."
    sources = book(PATIENT1, label=warning)
    g = ids(sources)
    answer = (
        f"- Vegetables of different colours. [{g['vegetables']}]\n"
        f"- The lisinopril label warns about salt substitutes that contain potassium. [L1]"
        f"[{g['caution:medicine']}]"
    )

    assert diet_failures(answer, sources) == []
    assert "L1" in release_diet(answer, sources).cited


def test_an_unknown_or_unverified_source_blocks_the_release():
    sources = book(PATIENT1)
    answer = good_answer(sources) + "\n- Fish twice a week. [D9]"

    assert release_diet(answer, sources).blocked


def test_a_paper_line_may_not_add_a_condition_word_the_papers_lack():
    sources = book(PATIENT1)
    g = ids(sources)
    answer = (
        "Your papers limit sodium because of your heart failure. [D1]\n"
        f"- Ask about potassium. [{g['caution:medicine']}]"
    )

    assert release_diet(answer, sources).blocked


def test_guidance_only_lines_are_checked_by_code_and_paper_lines_by_the_model():
    from app.qa.grounding import check_paper_support
    from tests.auth.helpers import make_settings
    from tests.fakes import FakeLLM

    sources = book(PATIENT1)
    general = frozenset(ids(sources).values())
    g = ids(sources)
    answer = (
        f"Your papers say to limit sodium to less than 2,000 mg per day. [D1]\n"
        f"- Include vegetables of different colours. [{g['vegetables']}]"
    )
    llm = FakeLLM()

    result = check_paper_support(
        answer,
        profile=PATIENT1,
        retrieved=sources.texts,
        llm=llm,
        settings=make_settings(),
        guidance_ids=general,
        code_checked_ids=general,
    )

    assert result.passed
    [call] = llm.calls
    assert "limit sodium" in call["user"] and "vegetables" not in call["user"]

    only_guidance = FakeLLM()
    passed = check_paper_support(
        f"- Include vegetables of different colours. [{g['vegetables']}]",
        profile=PATIENT1,
        retrieved=sources.texts,
        llm=only_guidance,
        settings=make_settings(),
        guidance_ids=general,
        code_checked_ids=general,
    )
    assert passed.passed and only_guidance.calls == []
