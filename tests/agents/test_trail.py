"""The steps shown under an answer: written by code from the route the graph reported."""

from app.agents.trail import agent_trail


def test_one_question_shows_the_safety_check_the_planner_and_its_agent():
    assert agent_trail(task="MEDICINE", outcome="answered", planned=True) == [
        "Safety check",
        "Planner",
        "Medication agent",
    ]


def test_a_split_question_shows_how_many_parts_and_each_agent_once():
    assert agent_trail(task="MULTI:MEDICINE+SCHEDULE", outcome="answered", planned=True) == [
        "Safety check",
        "Planner: 2 parts",
        "Medication agent",
        "Schedule agent",
    ]
    assert agent_trail(task="MULTI:MEDICINE+MEDICINE", outcome="answered", planned=True)[-1] == (
        "Medication agent"
    )


def test_a_reply_code_wrote_says_so():
    assert agent_trail(task="PAPER_EXCERPT", outcome="answered", planned=True)[-1] == (
        "Written by code from your papers"
    )
    assert agent_trail(task="DIET_LIST", outcome="answered", planned=False) == [
        "Safety check",
        "Written by code from the diet guidance",
    ]


def test_without_the_planner_or_for_an_emergency():
    assert agent_trail(task="DIET", outcome="answered", planned=False) == [
        "Safety check",
        "Diet agent",
    ]
    assert agent_trail(task="NONE", outcome="emergency", planned=True) == []
