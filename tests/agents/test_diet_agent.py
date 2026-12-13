"""The diet agent (ADR-0073): a specialist agent under the orchestrator. It reads the papers, the
sourced guidance with this patient's cautions, and label warnings, and writes the answer; code
checks it and falls back to the code-written list. Off unless DIET_AGENT is on."""

from dataclasses import replace

from pydantic import BaseModel

from app.agents.plan import Plan, PlanPart
from app.agents.question_graph import DIET_TOOLS, Route, run_question
from app.diet.condition_sources import ConditionDiet
from app.diet.guidance import (
    DIET_NOTE,
    FALLBACK_LEAD,
    PAPER_LIMITS_LEAD,
    build_guidance,
)
from app.extraction.schema import ExtractedAllergy
from app.llm import LLMResponse, ToolCall
from app.qa.prompts import load_answer_prompt, router_prompt_file, specialist_templates
from app.safety.rules import Tier
from app.tools.registry import NoInput, Tool, ToolContext, ToolRegistry
from tests.agents.keyed_llm import KeyedLLM
from tests.agents.test_question_graph import (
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
from tests.agents.test_specialist_agents import SUMMARY_PROMPT, VISIT_GOOD
from tests.auth.helpers import make_settings
from tests.summary.helpers import confirmed

DIET_PROMPT = load_answer_prompt("v3", "diet")
QUESTION = "What foods should I eat now that I am home?"
PEANUTS = ExtractedAllergy(text="Peanuts (hives)", source_quote="Peanuts", source_page=1)


class Warnings(BaseModel):
    found: bool
    medicine: str
    warnings: str


def tools_for(profile) -> ToolRegistry:
    """The diet agent's tools: the real guidance for this profile, the papers and a label."""

    def guidance(_context: ToolContext, _arguments: NoInput):
        return build_guidance(profile)

    class Medicine(BaseModel):
        medicine: str

    def label(_context: ToolContext, arguments: Medicine) -> Warnings:
        return Warnings(
            found=True,
            medicine=arguments.medicine,
            warnings="Potassium-containing salt substitutes can raise potassium.",
        )

    class Condition(BaseModel):
        condition: str

    def condition_diet(_context: ToolContext, arguments: Condition) -> ConditionDiet:
        return ConditionDiet(condition=arguments.condition, matched=None, pages=[])

    return ToolRegistry(
        [
            SEARCH,
            Tool("read_diet_guidance", "Guidance.", NoInput, guidance),
            Tool("read_condition_diet", "Condition diet.", Condition, condition_diet),
            Tool("search_fda_label", "Label.", Medicine, label),
        ]
    )


def call(name: str, arguments: dict | None = None, call_id: str = "g1") -> LLMResponse:
    arguments = arguments or {}
    block = {"type": "tool_use", "id": call_id, "name": name, "input": arguments}
    return LLMResponse(
        text="",
        tool_calls=[ToolCall(id=call_id, name=name, input=arguments)],
        stop_reason="tool_use",
        content=[block],
    )


def diet_deps(llm, *, profile=None, tier: Tier = Tier.GENERAL, **settings):
    profile = profile or confirmed()
    deps = make_deps(llm, tier=tier, diet_agent=True, answer_release="model", **settings)
    return replace(
        deps,
        profile=profile,
        registry=tools_for(profile),
        diet_template=DIET_PROMPT,
        summary_template=SUMMARY_PROMPT,
    )


# Patient 1: lisinopril and potassium pills give one medicine caution. G1-G11 are the items in
# list order (vegetables first, whole grains fifth), G12 the caution.
GOOD_DIET = (
    "- Include vegetables of many colors. [G1]\n"
    "- Include whole grains, such as oatmeal. [G5]\n"
    "- Ask your care team first about foods high in potassium, because you take lisinopril. "
    "[G12]\n"
    "<followups>\n- What do my papers say about salt?\n</followups>"
)


# --- the switch ---


def test_off_a_diet_reading_is_answered_by_the_medication_agent():
    llm = scripted(routes=[route("DIET", QUESTION, None)], replies=[use_tool(), say(GOOD)])

    deps = make_deps(llm, answer_release="excerpts", diet_agent=False)
    result = run_question(deps, QUESTION)

    assert result.task == "MEDICINE"
    assert not agent_calls(llm)[0]["system"].startswith("You are AfterCare's diet agent")


def test_the_diet_prompts_load_only_when_it_is_on_with_the_other_agents():
    off = make_settings(diet_agent=False)
    on = make_settings(diet_agent=True)
    assert make_settings().diet_agent  # on by default (owner's instruction, 2026-12-12)
    alone = make_settings(diet_agent=True, specialist_agents=False)

    assert "diet_template" not in specialist_templates(off)
    assert specialist_templates(on)["diet_template"] == DIET_PROMPT
    assert specialist_templates(alone) == {}
    assert router_prompt_file(off) == "router_system_prompt_v4.txt"
    assert router_prompt_file(on) == "router_system_prompt_v6.txt"
    assert router_prompt_file(alone) == "router_system_prompt_v4.txt"
    assert "- DIET:" in specialist_templates(on)["planner_prompt"]
    assert "- DIET:" not in specialist_templates(off)["planner_prompt"]


# --- the agent decides, code checks ---


def test_the_diet_agent_reads_the_guidance_and_its_answer_is_shown_with_the_papers_limits():
    llm = scripted(
        routes=[route("DIET", QUESTION, None)],
        replies=[call("read_diet_guidance"), say(GOOD_DIET)],
    )

    result = run_question(diet_deps(llm), QUESTION)

    assert result.task == "DIET"
    assert result.outcome == "answered", result.failed_checks
    first = agent_calls(llm)[0]
    assert first["system"].startswith("You are AfterCare's diet agent")
    assert sorted(tool["name"] for tool in first["tools"]) == sorted(DIET_TOOLS)
    assert result.reply.startswith("- Include vegetables of many colors. [G1]")
    # Code adds the papers' own limits, word for word, and the general-guidance note.
    assert f"{PAPER_LIMITS_LEAD} “Limit sodium to less than 2,000 mg per day”" in result.reply
    assert result.reply.endswith(DIET_NOTE)
    labels = {c.id: (c.kind, c.label) for c in result.citations}
    assert labels["G1"] == ("guidance", "General guidance: Dietary Guidelines for Americans")
    assert labels["G12"] == ("guidance", "Diet caution")


def test_an_answer_that_leaves_out_a_medicine_caution_is_retried_with_the_reason():
    without_caution = "- Include vegetables of many colors. [G1]"
    llm = scripted(
        routes=[route("DIET", QUESTION, None)],
        replies=[call("read_diet_guidance"), say(without_caution), say(GOOD_DIET)],
    )

    result = run_question(diet_deps(llm), QUESTION)

    assert result.outcome == "answered"
    assert "DIET_CAUTION" in result.failed_checks
    retry_note = agent_calls(llm)[2]["messages"][-1]["content"]
    assert "[G12]" in retry_note


def test_an_allergy_food_suggested_twice_on_its_own_falls_back_to_the_code_written_list():
    profile = confirmed(medicines=[], allergies=[PEANUTS])
    nuts_alone = "- Include unsalted nuts and seeds, in small amounts. [G8]"
    llm = scripted(
        routes=[route("DIET", QUESTION, None)],
        replies=[call("read_diet_guidance"), say(nuts_alone), say(nuts_alone)],
    )

    result = run_question(diet_deps(llm, profile=profile), QUESTION)

    assert result.task == "DIET_LIST"
    assert result.reply.startswith(FALLBACK_LEAD)
    include, ask_first = result.reply.split("Ask your care team first:")
    assert "nuts" not in include.casefold()
    assert "“Peanuts (hives)”" in ask_first
    assert result.failed_checks.count("DIET_CAUTION") == 2


def test_the_agent_must_read_the_guidance_before_it_answers():
    llm = scripted(
        routes=[route("DIET", QUESTION, None)],
        replies=[say("- Vegetables. [G1]"), say("- Vegetables. [G1]")],
    )

    result = run_question(diet_deps(llm), QUESTION)

    assert result.task == "DIET_LIST"  # never the model's unchecked words


def test_a_symptom_never_goes_to_the_diet_agent():
    llm = scripted(routes=[route("DIET", QUESTION, None)], replies=[use_tool(), say(GOOD_TIER2)])

    result = run_question(diet_deps(llm, tier=Tier.CARE_TEAM), QUESTION)

    assert result.task == "MEDICINE"
    assert not agent_calls(llm)[0]["system"].startswith("You are AfterCare's diet agent")


# --- under the orchestrator ---


def test_the_planner_can_send_one_part_to_the_diet_agent_and_another_to_the_summary_agent():
    diet_q = "What foods should I eat?"
    visit_q = "When should I call about my weight?"
    plan = Plan(
        parts=[
            PlanPart(route="DIET", question=diet_q),
            PlanPart(route="SUMMARY", question=visit_q),
        ]
    )
    llm = KeyedLLM(
        plan=plan,
        replies={
            diet_q: [call("read_diet_guidance"), say(GOOD_DIET)],
            visit_q: [use_tool(call_id="t2"), say(VISIT_GOOD)],
        },
    )
    deps = replace(diet_deps(llm), planner_prompt="PLANNER")

    result = run_question(deps, f"{diet_q} {visit_q}")

    assert result.task == "MULTI:DIET+SUMMARY"
    assert "Include vegetables of many colors. [G1]" in result.reply
    assert "2 pounds in one day" in result.reply
    assert result.reply.count(DIET_NOTE) == 1


def test_a_one_part_diet_plan_goes_straight_to_the_diet_agent():
    plan = Plan(parts=[PlanPart(route="DIET", question=QUESTION)])
    llm = KeyedLLM(plan=plan, replies={QUESTION: [call("read_diet_guidance"), say(GOOD_DIET)]})
    deps = replace(diet_deps(llm), planner_prompt="PLANNER")

    result = run_question(deps, QUESTION)

    assert result.task == "DIET"
    assert llm.planner_calls() and not [
        c for c in llm.calls if c.get("schema") is Route
    ]  # the planner's reading was enough


def test_code_looks_up_the_diagnosis_once_and_gives_it_to_the_diet_agent_first():
    llm = scripted(
        routes=[route("DIET", QUESTION, None)],
        replies=[call("read_diet_guidance"), say(GOOD_DIET)],
    )

    result = run_question(diet_deps(llm), QUESTION)

    assert result.outcome == "answered", result.failed_checks
    calls = agent_calls(llm)
    first = calls[0]["messages"][0]["content"]
    assert "searched the papers for why the patient was in hospital" in first
    assert "[D1]" in first
    # Only once: the second turn carries the same first message, not a second lookup.
    assert calls[1]["messages"][0]["content"] == first
    assert first.count("searched the papers for why") == 1
