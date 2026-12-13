"""The understanding eval's scoring (ADR-0070), with a scripted model: no network."""

from app.agents.plan import Plan, PlanPart
from app.agents.question_graph import Route
from app.llm import LLMUnavailable
from app.memory.session import Recall
from tests.auth.helpers import make_settings
from tests.eval.profiles import PROFILES
from tests.eval.understanding_eval import (
    Reading,
    checked_reading,
    load_cases,
    profile_for,
    run,
    score,
)
from tests.fakes import FakeLLM

P1 = PROFILES["P1"]


def test_every_case_is_well_formed():
    patient, cases = load_cases()
    assert patient in PROFILES
    assert len({c["id"] for c in cases}) == len(cases)
    names = {m.name_as_written for m in PROFILES[patient].medicines}
    for case in cases:
        assert set(case.get("aliases", {})) <= names
        expect = case["expect"]
        assert expect["ask"] in ("LIST", "NEW", "STOPPED", "PURPOSE", "OTHER")
        assert expect["focus"] is None or expect["focus"] in names
        assert not (expect["unclear"] and expect["focus"])


def test_a_case_may_store_other_names_for_one_medicine():
    case = {"aliases": {"furosemide": ["LASIX", "water pill"]}}
    profile = profile_for(P1, case)
    furosemide = next(m for m in profile.medicines if m.name_as_written == "furosemide")
    assert furosemide.other_names == ["LASIX", "water pill"]
    assert profile_for(P1, {}) == P1


def test_the_reading_is_scored_after_codes_checks():
    # The model wrote a medicine the message never mentions: code treats it as a guess.
    decision = Route(
        route="MEDICINE",
        rewritten_question="q",
        focus_medicine="furosemide",
        ask="PURPOSE",
    )
    reading = checked_reading(P1, "what is my water pill for", Recall(), decision)
    assert reading == Reading(ask="PURPOSE", focus=None, unclear=True, route="MEDICINE")
    assert score({"ask": "PURPOSE", "focus": None, "unclear": True}, reading) == {
        "ask": True,
        "focus": True,
        "unclear": True,
        "route": True,  # no route expected, so it is not scored
    }
    expected_diet = {"ask": "PURPOSE", "focus": None, "unclear": True, "route": "DIET"}
    assert not score(expected_diet, reading)["route"]


def test_a_plan_is_read_from_its_medicine_parts():
    plan = Plan(
        parts=[
            PlanPart(route="MEDICINE", question="what is lasix for", ask="PURPOSE"),
            PlanPart(route="SUMMARY", question="when is my visit"),
        ]
    )
    reading = checked_reading(P1, "what is lasix for and when is my visit", Recall(), plan)
    assert (reading.ask, reading.parts) == ("PURPOSE", 1)


def test_run_counts_a_wrong_reading_and_a_model_error():
    right = Route(route="MEDICINE", rewritten_question="q", ask="PURPOSE")
    wrong = Route(route="MEDICINE", rewritten_question="q", ask="OTHER")
    llm = FakeLLM(extractions=[right, wrong, LLMUnavailable("down")])

    rows, _ = run(
        llm, make_settings(), prompt="router", version="v3", runs=1, only={"PA1", "PA2", "PA3"}
    )

    assert [r["ok"] for r in rows] == [True, False, False]
    assert rows[2]["error"] == "LLMUnavailable"
