"""The planner's plan is checked by code before any part runs (orchestrator design, items 3-4a)."""

from app.agents.plan import Plan, PlanPart, clean_plan, orchestrator_on
from app.safety.rules import Tier
from tests.auth.helpers import make_settings
from tests.summary.helpers import confirmed

PROFILE = confirmed()


def part(route: str, question: str, focus: str | None = None) -> PlanPart:
    return PlanPart(route=route, question=question, focus_medicine=focus)


def clean(parts: list[PlanPart], question: str, tier: Tier = Tier.GENERAL):
    return clean_plan(Plan(parts=parts), profile=PROFILE, question=question, tier=tier, max_parts=3)


def test_more_than_three_parts_keeps_the_first_three():
    parts = [
        part("SUMMARY", "when is my visit"),
        part("SCHEDULE", "when do I take my pills"),
        part("MEDICINE", "what is furosemide", "furosemide"),
        part("OUT_OF_SCOPE", "what is the weather"),
    ]

    # Each part keeps the patient's words, as a plan must (it may not add words of its own).
    result = clean(
        parts, "when is my visit, when do I take my pills, what is furosemide, what is the weather?"
    )

    assert result is not None
    assert [p.route for p in result.parts] == ["SUMMARY", "SCHEDULE", "MEDICINE"]
    assert result.truncated is True


def test_same_route_and_focus_are_merged_into_one_part():
    result = clean(
        [
            part("MEDICINE", "how much furosemide", "furosemide"),
            part("MEDICINE", "when do I take furosemide", "furosemide"),
        ],
        "how much furosemide and when do I take furosemide?",
    )

    assert result is not None
    assert len(result.parts) == 1
    assert result.truncated is False


def test_unknown_focus_medicine_is_dropped():
    result = clean(
        [part("MEDICINE", "is aspirin ok", "aspirin"), part("SUMMARY", "when is my visit")],
        "is aspirin ok and when is my visit?",
    )

    assert result is not None
    assert result.parts[0].focus_medicine is None


def test_a_known_focus_uses_the_profiles_own_name():
    result = clean(
        [part("MEDICINE", "is Lasix ok", "lasix"), part("SUMMARY", "when is my visit")],
        "is Lasix ok and when is my visit?",
    )

    assert result is not None
    assert result.parts[0].focus_medicine == "furosemide"


def test_tier2_is_never_split():
    question = "my ankles are swelling, and when is my visit?"

    result = clean(
        [part("MEDICINE", "my ankles are swelling"), part("SUMMARY", "when is my visit")],
        question,
        tier=Tier.CARE_TEAM,
    )

    assert result is not None
    assert len(result.parts) == 1
    assert result.parts[0].route == "MEDICINE"
    assert result.parts[0].question == question


def test_plan_rejected_when_a_part_adds_a_word_the_patient_never_used():
    result = clean(
        [part("MEDICINE", "how much furosemide", "furosemide"), part("SUMMARY", "visit date")],
        "how much furosemide, and when is my visit?",
    )

    assert result is None


def test_plan_rejected_when_purpose_is_dropped():
    result = clean(
        [part("MEDICINE", "furosemide dose?", "furosemide"), part("SUMMARY", "when is my visit?")],
        "What is furosemide for and when is my visit?",
    )

    assert result is None


def test_plan_kept_when_a_part_still_asks_the_purpose():
    result = clean(
        [
            part("MEDICINE", "What is furosemide for?", "furosemide"),
            part("SUMMARY", "when is my visit?"),
        ],
        "What is furosemide for and when is my visit?",
    )

    assert result is not None
    assert len(result.parts) == 2


def test_plan_rejected_when_a_named_medicine_is_dropped():
    result = clean(
        [part("MEDICINE", "when do I take furosemide", "furosemide"), part("SUMMARY", "visit?")],
        "when do I take furosemide and metoprolol, and when is my visit?",
    )

    assert result is None


def test_the_orchestrator_and_the_specialist_agents_are_on_by_default():
    # ADR-0074 (user-directed 2026-12-12): they are what the project is.
    settings = make_settings()

    assert settings.orchestrator and settings.specialist_agents
    assert settings.router_prompt_version == "v4"
    assert orchestrator_on(settings)


def test_orchestrator_needs_specialist_agents():
    assert not orchestrator_on(make_settings(orchestrator=True, specialist_agents=False))
    assert not orchestrator_on(make_settings(orchestrator=False, specialist_agents=True))
    assert not orchestrator_on(make_settings(orchestrator=False, specialist_agents=False))
    assert orchestrator_on(make_settings(orchestrator=True, specialist_agents=True))


def test_plan_rejected_when_purpose_is_dropped_for_one_of_two_medicines():
    result = clean(
        [
            part("MEDICINE", "What is furosemide for?", "furosemide"),
            part("MEDICINE", "Tell me about metoprolol succinate ER.", "metoprolol succinate ER"),
        ],
        "What are furosemide and metoprolol succinate ER for?",
    )

    assert result is None


def test_a_medicine_outside_the_purpose_question_may_be_asked_another_way():
    result = clean(
        [
            part("MEDICINE", "What is furosemide for?", "furosemide"),
            part("MEDICINE", "When do I take lisinopril?", "lisinopril"),
        ],
        "What is furosemide for? When do I take lisinopril?",
    )

    assert result is not None
    assert len(result.parts) == 2


def test_plan_rejected_when_a_part_names_a_medicine_the_patient_did_not():
    result = clean(
        [
            part("MEDICINE", "How much furosemide do I take?", "furosemide"),
            part("SUMMARY", "When should I call about my weight?"),
        ],
        "How much of my water pill do I take, and when should I call about my weight?",
    )

    assert result is None


def test_plan_rejected_when_part_of_the_question_is_dropped():
    result = clean(
        [part("MEDICINE", "What is furosemide for?", "furosemide")],
        "What is furosemide for and can I drink alcohol with it?",
    )

    assert result is None
