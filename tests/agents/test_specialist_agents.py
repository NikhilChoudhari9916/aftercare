"""The summary and schedule agents (ADR-0063): each one only behind the switch, with its own
prompt and tools, and every safety check unchanged."""

from dataclasses import replace

import pytest
from pydantic import BaseModel

from app.agents.question_graph import (
    ALL_AGENT_TOOLS,
    MEDICATION_TOOLS,
    SCHEDULE_REPLY,
    SCHEDULE_TOOLS,
    SUMMARY_TOOLS,
    run_question,
)
from app.prompts import load_prompt
from app.qa.care_lead import care_team_lead
from app.qa.prompts import PLACEHOLDERS, load_answer_prompt, specialist_templates
from app.qa.validators import fallback_message
from app.safety.messages import TIER1_MESSAGE
from app.safety.rules import Tier
from app.tools.registry import NoInput, Tool, ToolContext, ToolRegistry
from tests.agents.test_question_graph import (
    BAD,
    D1,
    D4,
    GOOD,
    GOOD_TIER2,
    SEARCH,
    agent_calls,
    make_deps,
    route,
    say,
    scripted,
    use_tool,
)
from tests.auth.helpers import make_settings

SUMMARY_PROMPT = load_answer_prompt("v2", "summary")  # the default since 2026-12-13
SCHEDULE_PROMPT = load_answer_prompt("v3", "schedule")  # may cite the schedule (ADR-0076)
VISIT_GOOD = (
    "<analysis>checked</analysis>\n"
    "Your discharge papers say to call if you gain more than 2 pounds in one day. [D4]\n"
    "<followups>\n- What follow-up visits are listed?\n</followups>"
)


class Empty(BaseModel):
    pass


def _nothing(_context: ToolContext, _arguments: NoInput) -> Empty:
    return Empty()


def fake_tool(name: str) -> Tool:
    return Tool(name=name, description=name, input_model=NoInput, handler=_nothing)


# Every tool any agent may have (search_fda_label belongs to the diet agent only, ADR-0073), so
# each test can see the narrowing.
ALL_TOOLS = ToolRegistry(
    [SEARCH, *(fake_tool(name) for name in ALL_AGENT_TOOLS if name != SEARCH.name)]
)


def specialist_deps(llm, *, on: bool = True, tier: Tier = Tier.GENERAL, **settings):
    deps = make_deps(llm, tier=tier, answer_release="excerpts", specialist_agents=on, **settings)
    return replace(
        deps,
        registry=ALL_TOOLS,
        summary_template=SUMMARY_PROMPT,
        schedule_template=SCHEDULE_PROMPT,
    )


def offered_tools(llm) -> list[str]:
    return [tool["name"] for tool in agent_calls(llm)[0]["tools"]]


# --- the switch: off keeps today's behavior exactly ---


def test_off_a_summary_route_is_answered_by_the_medication_agent():
    llm = scripted(
        routes=[route("SUMMARY", "when is my next visit", None)],
        replies=[use_tool(), say(GOOD)],
    )

    result = run_question(specialist_deps(llm, on=False), "when is my next visit")

    assert result.task == "MEDICINE"
    assert agent_calls(llm)[0]["system"].startswith("You are AfterCare. Explain ONLY")
    assert sorted(offered_tools(llm)) == sorted(MEDICATION_TOOLS)


def test_off_a_schedule_question_still_gets_the_fixed_reply():
    llm = scripted(routes=[route("SCHEDULE", "when do I take furosemide", "furosemide")])

    result = run_question(specialist_deps(llm, on=False), "when do I take furosemide")

    assert result.outcome == "redirect"
    assert result.reply == SCHEDULE_REPLY
    assert agent_calls(llm) == []


def test_off_no_specialist_prompt_is_loaded():
    assert specialist_templates(make_settings(specialist_agents=False)) == {}


def test_on_both_specialist_prompts_are_loaded():
    templates = specialist_templates(
        make_settings(specialist_agents=True, orchestrator=False, diet_agent=False)
    )

    assert templates == {"summary_template": SUMMARY_PROMPT, "schedule_template": SCHEDULE_PROMPT}


# --- the summary agent ---


def test_a_summary_question_goes_to_the_summary_agent_with_its_own_prompt_and_tools():
    llm = scripted(
        routes=[route("SUMMARY", "when should I call about my weight", None)],
        replies=[use_tool(), say(VISIT_GOOD)],
    )

    result = run_question(specialist_deps(llm), "when should I call about my weight")

    assert result.task == "SUMMARY"
    assert result.outcome == "answered"
    assert D4 in result.reply
    assert [c.id for c in result.citations] == ["D4"]
    # Code picks the buttons and ignores the model's <followups> block (#65).
    assert result.followups == [
        "What changed?",
        "Which medicine was stopped?",
        "What follow-up visits are listed?",
    ]
    assert agent_calls(llm)[0]["system"].startswith("You are AfterCare's summary agent.")
    assert sorted(offered_tools(llm)) == sorted(SUMMARY_TOOLS)


def test_the_summary_agent_is_checked_and_falls_back_like_the_medication_agent():
    llm = scripted(
        routes=[route("SUMMARY", "when is my next visit", None)],
        replies=[use_tool(), say(BAD), say(BAD)],
    )
    deps = specialist_deps(llm)

    result = run_question(deps, "when is my next visit")

    assert result.outcome == "fallback"
    assert result.attempts == 2
    assert result.reply == fallback_message(deps.profile)
    assert "UNKNOWN_CITATION" in result.failed_checks


# --- the schedule agent ---


def test_a_schedule_question_goes_to_the_schedule_agent_and_code_adds_the_schedule_line():
    llm = scripted(
        routes=[route("SCHEDULE", "when do I take furosemide", "furosemide")],
        replies=[use_tool(), say(GOOD)],
    )

    result = run_question(specialist_deps(llm), "when do I take furosemide")

    assert result.task == "SCHEDULE"
    assert result.outcome == "answered"
    assert D1 in result.reply
    assert result.reply.endswith(f"\n\n{SCHEDULE_REPLY}")
    assert [c.id for c in result.citations] == ["D1"]
    assert agent_calls(llm)[0]["system"].startswith("You are AfterCare's schedule agent.")
    assert sorted(offered_tools(llm)) == sorted(SCHEDULE_TOOLS)


def test_the_schedule_agent_cannot_call_the_drug_label_tool():
    answer = say("Your uploaded papers don't provide that information.")
    llm = scripted(
        routes=[route("SCHEDULE", "when do I take furosemide", "furosemide")],
        replies=[use_tool("search_fda_label"), use_tool(), answer],
    )

    run_question(specialist_deps(llm), "when do I take furosemide")

    returned = agent_calls(llm)[1]["messages"][-1]["content"][0]
    assert returned["is_error"] is True
    assert "no tool with that name" in returned["content"]


def test_the_schedule_line_is_never_added_to_the_911_words():
    llm = scripted(
        routes=[route("SCHEDULE", "when do I take furosemide", "furosemide")],
        replies=[say(TIER1_MESSAGE)],
    )

    result = run_question(specialist_deps(llm), "when do I take furosemide")

    assert result.outcome == "emergency"
    assert result.reply == TIER1_MESSAGE


# --- the safety rules stay as they are ---


def test_an_emergency_still_reaches_no_agent_with_the_switch_on():
    llm = scripted()

    result = run_question(specialist_deps(llm, tier=Tier.EMERGENCY), "my chest hurts")

    assert result.reply == TIER1_MESSAGE
    assert llm.calls == []


@pytest.mark.parametrize("routed", ["SUMMARY", "SCHEDULE"])
def test_a_symptom_still_goes_to_the_medication_agent(routed):
    llm = scripted(
        routes=[route(routed, "my ankles are swollen", None)],
        replies=[use_tool(), say(GOOD_TIER2)],
    )
    deps = specialist_deps(llm, tier=Tier.CARE_TEAM)

    result = run_question(deps, "my ankles are swollen")

    assert result.task == "MEDICINE"
    assert result.reply.startswith(care_team_lead(deps.profile))
    assert SCHEDULE_REPLY not in result.reply
    assert sorted(offered_tools(llm)) == sorted(MEDICATION_TOOLS)


@pytest.mark.parametrize("routed", ["SUMMARY", "SCHEDULE"])
def test_the_tool_call_limit_also_stops_the_new_agents(routed):
    llm = scripted(
        routes=[route(routed, "when is my next visit", None)],
        replies=[use_tool(call_id=f"t{n}") for n in range(1, 4)],
    )

    result = run_question(specialist_deps(llm, max_tool_calls=2), "when is my next visit")

    assert result.outcome == "fallback"
    assert result.fallback_reason == "tool_limit"
    assert len(result.tool_names) == 2
    assert SCHEDULE_REPLY not in result.reply


# --- the prompt files ---


@pytest.mark.parametrize("agent", ["summary", "schedule"])
def test_each_agent_prompt_keeps_the_placeholders_and_the_safety_rules(agent):
    text = load_answer_prompt("v1", agent)

    assert all("{" + name + "}" in text for name in PLACEHOLDERS)
    assert "Never tell someone to start, stop, skip, double or change a medicine." in text
    assert "A Tier 2 answer must start with the care-team name and phone number" in text
    assert "Use only [D#] citations." in text


def test_router_v2_offers_the_summary_route():
    text = load_prompt("router_system_prompt_v2.txt")

    assert "- SUMMARY:" in text
    assert "When you are unsure, choose MEDICINE." in text


def test_an_unknown_agent_prompt_is_refused():
    with pytest.raises(ValueError):
        load_answer_prompt("v1", "diet")


def test_the_summary_agent_is_given_the_papers_diagnosis_passages_before_its_first_turn():
    llm = scripted(
        routes=[route("SUMMARY", "explain my condition", None)],
        replies=[use_tool(), say(VISIT_GOOD)],
    )

    run_question(specialist_deps(llm, on=True), "explain my condition")

    first = agent_calls(llm)[0]["messages"][0]["content"]
    assert "searched the papers for why the patient was in hospital" in first
