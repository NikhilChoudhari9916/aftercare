"""The orchestrator (ADR-0065, Proposed): behind ORCHESTRATOR, a planner splits a question into
parts, each part runs the same code paths and specialist loop as a whole question, and code
merges them. Every limit is per question, and every check still runs on every part."""

import threading
import time
from dataclasses import replace

from app.agents.plan import Plan, PlanPart
from app.agents.question_graph import Route, run_question
from app.agents.replies import PLAN_TRUNCATED_REPLY, fallback_reply
from app.llm import LLMResponse, LLMUnavailable, ToolCall
from app.memory.session import Recall, Turn
from app.qa.grounding import CLARIFY_MEDICINE
from app.safety.messages import TIER1_MESSAGE
from app.safety.rules import Tier
from app.tools.registry import Tool, ToolContext, ToolRegistry
from app.tracing import TraceBuffer, current_trace
from tests.agents.keyed_llm import KeyedLLM
from tests.agents.test_question_graph import GOOD, SEARCH, say, use_tool
from tests.agents.test_specialist_agents import ALL_TOOLS, VISIT_GOOD, specialist_deps

QUESTION = "How much furosemide do I take, and when should I call about my weight?"
MED_Q = "How much furosemide do I take?"
SUM_Q = "When should I call about my weight?"
TWO_PARTS = Plan(
    parts=[
        PlanPart(route="MEDICINE", question=MED_Q, focus_medicine="furosemide"),
        PlanPart(route="SUMMARY", question=SUM_Q),
    ]
)


def deps(llm, *, on: bool = True, tier: Tier = Tier.GENERAL, specialists=True, **settings):
    built = specialist_deps(llm, on=specialists, tier=tier, orchestrator=on, **settings)
    return replace(built, planner_prompt="PLANNER")


def both_answer() -> dict[str, list]:
    return {
        MED_Q: [use_tool(), say(GOOD)],
        SUM_Q: [use_tool(call_id="t2"), say(VISIT_GOOD)],
    }


def alone(question: str, route_name: str, replies: list) -> str:
    """Today's reply for one part's question asked on its own, with the switch off."""
    llm = KeyedLLM(
        routes=[Route(route=route_name, rewritten_question=question)], replies={question: replies}
    )
    return run_question(deps(llm, on=False), question).reply


# --- the switch ---


def test_switch_off_never_calls_the_planner():
    llm = KeyedLLM(
        routes=[Route(route="MEDICINE", rewritten_question=QUESTION)],
        replies={QUESTION: [use_tool(), say(GOOD)]},
    )

    result = run_question(deps(llm, on=False), QUESTION)

    assert llm.planner_calls() == []
    assert result.task == "MEDICINE"


def test_switch_on_without_specialists_never_calls_the_planner():
    llm = KeyedLLM(
        routes=[Route(route="MEDICINE", rewritten_question=QUESTION)],
        replies={QUESTION: [use_tool(), say(GOOD)]},
    )

    run_question(deps(llm, specialists=False), QUESTION)

    assert llm.planner_calls() == []


# --- one part: today's path ---


def test_one_part_plan_matches_todays_result():
    plan = Plan(parts=[PlanPart(route="MEDICINE", question=MED_Q, focus_medicine="furosemide")])
    llm = KeyedLLM(plan=plan, replies={MED_Q: [use_tool(), say(GOOD)]})

    result = run_question(deps(llm), MED_Q)

    assert result.task == "MEDICINE"
    assert result.reply == alone(MED_Q, "MEDICINE", [use_tool(), say(GOOD)])
    assert [c.id for c in result.citations] == ["D1"]


def test_a_lone_out_of_scope_plan_still_asks_the_router():
    # A one-part plan skips the router's model call, so a planner slip would be final. Saying
    # "out of scope" refuses the patient, so that one route gets the router's own reading too.
    question = "Can I take Advil for my back?"
    llm = KeyedLLM(
        plan=Plan(parts=[PlanPart(route="OUT_OF_SCOPE", question=question)]),
        routes=[Route(route="MEDICINE", rewritten_question=question)],
        replies={question: [use_tool(), say(GOOD)]},
    )

    result = run_question(deps(llm), question)

    assert [c for c in llm.calls if c.get("schema") is Route] != []
    assert result.task == "MEDICINE"
    assert result.outcome == "answered"


def test_the_router_can_still_agree_it_is_out_of_scope():
    question = "Can you help me with my car insurance?"
    llm = KeyedLLM(
        plan=Plan(parts=[PlanPart(route="OUT_OF_SCOPE", question=question)]),
        routes=[Route(route="OUT_OF_SCOPE", rewritten_question=question)],
    )

    result = run_question(deps(llm), question)

    assert result.task == "OUT_OF_SCOPE"
    assert result.outcome == "out_of_scope"


# --- several parts ---


def test_two_parts_are_both_answered_in_plan_order():
    llm = KeyedLLM(plan=TWO_PARTS, replies=both_answer())

    result = run_question(deps(llm), QUESTION)

    first = alone(MED_Q, "MEDICINE", [use_tool(), say(GOOD)])
    second = alone(SUM_Q, "SUMMARY", [use_tool(), say(VISIT_GOOD)])
    assert result.outcome == "answered"
    assert result.reply == f"{first}\n\n{second}"
    assert result.task == "MULTI:MEDICINE+SUMMARY"
    assert [c.id for c in result.citations] == ["D1", "D4"]
    assert result.focus_medicine == "furosemide"


def test_each_part_runs_the_code_paths_first():
    # "it" with no medicine named gets the fixed clarifying question, as a whole question would.
    vague = "When do I take it?"
    plan = Plan(
        parts=[
            # The planner reads this part as about one medicine it cannot name (ADR-0070).
            PlanPart(route="MEDICINE", question=vague, unclear_medicine=True),
            PlanPart(route="SUMMARY", question=SUM_Q),
        ]
    )
    llm = KeyedLLM(plan=plan, replies={SUM_Q: [use_tool(), say(VISIT_GOOD)]})

    result = run_question(deps(llm), f"{vague} {SUM_Q}")

    assert result.reply.startswith(CLARIFY_MEDICINE)
    assert len(llm.agent_prompts()) == 2  # only the summary part reached an agent
    assert result.task == "MULTI:CLARIFY+SUMMARY"


def test_one_part_fails_the_other_is_still_shown():
    llm = KeyedLLM(
        plan=TWO_PARTS,
        replies={MED_Q: [use_tool(), say(GOOD)], SUM_Q: [LLMUnavailable("down")]},
    )

    result = run_question(deps(llm), QUESTION)

    first = alone(MED_Q, "MEDICINE", [use_tool(), say(GOOD)])
    fallback = fallback_reply(deps(llm).profile, Tier.GENERAL)
    assert result.outcome == "answered"
    assert result.reply == f"{first}\n\n{fallback}"


def test_a_911_reply_in_a_part_makes_the_whole_reply_911():
    llm = KeyedLLM(
        plan=TWO_PARTS,
        replies={MED_Q: [use_tool(), say(GOOD)], SUM_Q: [say(TIER1_MESSAGE)]},
    )

    result = run_question(deps(llm), QUESTION)

    assert result.reply == TIER1_MESSAGE
    assert result.outcome == "emergency"
    assert result.citations == []


# --- when the plan is not used ---


def test_tier2_question_is_not_split():
    symptom = "My ankles are swelling, and when is my visit?"
    llm = KeyedLLM(
        plan=TWO_PARTS,
        routes=[Route(route="MEDICINE", rewritten_question=symptom)],
        replies={symptom: [use_tool(), say(GOOD)]},
    )

    run_question(deps(llm, tier=Tier.CARE_TEAM), symptom)

    assert llm.planner_calls() == []


def test_planner_error_uses_the_router():
    llm = KeyedLLM(
        plan=LLMUnavailable("down"),
        routes=[Route(route="MEDICINE", rewritten_question=QUESTION)],
        replies={QUESTION: [use_tool(), say(GOOD)]},
    )

    result = run_question(deps(llm), QUESTION)

    assert len(llm.planner_calls()) == 1
    assert result.task == "MEDICINE"
    assert result.outcome == "answered"


def test_rejected_plan_uses_the_router():
    question = "What is furosemide for, and when should I call about my weight?"
    dropped = Plan(
        parts=[
            PlanPart(route="MEDICINE", question=MED_Q, focus_medicine="furosemide"),
            PlanPart(route="SUMMARY", question=SUM_Q),
        ]
    )
    llm = KeyedLLM(
        plan=dropped,
        routes=[Route(route="MEDICINE", rewritten_question=question)],
        replies={question: [use_tool(), say(GOOD)]},
    )

    result = run_question(deps(llm), question)

    assert result.task == "MEDICINE"


# --- limits are per question ---


def four_tool_calls(prefix: str) -> LLMResponse:
    calls = [
        ToolCall(id=f"{prefix}{n}", name="search_patient_document", input={"query": "q"})
        for n in range(4)
    ]
    blocks = [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls]
    return LLMResponse(text="", tool_calls=calls, stop_reason="tool_use", content=blocks)


def test_parts_share_one_tool_budget():
    llm = KeyedLLM(
        plan=TWO_PARTS,
        replies={
            MED_Q: [four_tool_calls("a"), say(GOOD)],
            SUM_Q: [four_tool_calls("b"), say(VISIT_GOOD)],
        },
    )

    result = run_question(deps(llm), QUESTION)

    fallback = fallback_reply(deps(llm).profile, Tier.GENERAL)
    # 4 + 4 is more than the question's 6. The second part gets the 2 calls left, is told the
    # rest were skipped and still answers (ADR-0069); no part loses its whole answer, and no
    # more than 6 tools run in all.
    assert result.reply.count(fallback) == 0
    assert len(result.tool_names) == 6
    assert result.outcome == "answered"


def test_parts_share_the_question_timeout():
    times = iter([0.0, 0.0, 0.0])

    def clock() -> float:
        return next(times, 1000.0)

    llm = KeyedLLM(plan=TWO_PARTS, replies=both_answer())

    result = run_question(deps(llm, clock=clock), QUESTION)

    assert result.outcome == "fallback"
    assert llm.agent_prompts() == []


def test_part_tools_never_use_the_database_at_once():
    in_use = threading.Lock()
    overlaps: list[bool] = []

    def careful(context: ToolContext, arguments):
        overlaps.append(not in_use.acquire(blocking=False))
        time.sleep(0.05)
        if not overlaps[-1]:
            in_use.release()
        return SEARCH.handler(context, arguments)

    slow_search = Tool(
        name="search_patient_document",
        description="d",
        input_model=SEARCH.input_model,
        handler=careful,
    )
    registry = ToolRegistry(
        [slow_search, *(ALL_TOOLS._tools[n] for n in ALL_TOOLS.names if n != slow_search.name)]
    )
    llm = KeyedLLM(plan=TWO_PARTS, replies=both_answer())

    result = run_question(replace(deps(llm), registry=registry), QUESTION)

    assert result.outcome == "answered"
    # Two agent searches, plus the code's diagnosis lookup for the summary part; none overlap.
    assert overlaps == [False, False, False]


def test_part_steps_are_traced_with_a_prefix():
    buffer = TraceBuffer("request-1")
    token = current_trace.set(buffer)
    try:
        run_question(deps(KeyedLLM(plan=TWO_PARTS, replies=both_answer())), QUESTION)
    finally:
        current_trace.reset(token)

    names = [record.step for _, record in buffer.steps()]
    assert "planner" in names
    assert "parts" in names
    for n in (1, 2):
        assert f"part{n}:agent" in names
        assert f"part{n}:validators" in names
    assert not any("furosemide" in name or "weight" in name for name in names)


def test_a_guessed_medicine_name_still_gets_the_clarifying_question():
    question = "How much of my water pill do I take, and when should I call about my weight?"
    guessed = Plan(
        parts=[
            PlanPart(route="MEDICINE", question=MED_Q, focus_medicine="furosemide"),
            PlanPart(route="SUMMARY", question=SUM_Q),
        ]
    )
    # Code rejects the plan (it added a medicine the patient did not name), and the router's
    # guess is caught too: "water pill" is not one of the patient's names for a medicine.
    llm = KeyedLLM(
        plan=guessed,
        routes=[Route(route="MEDICINE", rewritten_question=question, focus_medicine="furosemide")],
        replies=both_answer(),
    )

    result = run_question(deps(llm), question)

    assert result.reply == CLARIFY_MEDICINE
    assert llm.agent_prompts() == []


# --- review fixes: the planner's medicine, dropped parts, code-written words ---


def test_a_parts_medicine_comes_from_the_planner_not_the_earlier_conversation():
    # "it" in part 2 is furosemide (the planner's checked focus), even when the last turn was
    # about metoprolol, and with no earlier turn it is not a "which medicine?" question.
    vague = "When do I take it?"
    plan = Plan(
        parts=[
            PlanPart(route="MEDICINE", question=MED_Q, focus_medicine="furosemide"),
            PlanPart(route="SCHEDULE", question=vague, focus_medicine="furosemide"),
        ]
    )
    earlier = Recall(turns=(Turn("What is metoprolol succinate ER for?", "It is for the heart."),))
    for recall in (earlier, Recall()):
        llm = KeyedLLM(
            plan=plan,
            replies={
                MED_Q: [use_tool(), say(GOOD)],
                "When do I take furosemide?": [use_tool(call_id="t2"), say(GOOD)],
            },
        )

        result = run_question(replace(deps(llm), recall=recall), f"{MED_Q} {vague}")

        assert result.outcome == "answered"
        assert result.task == "MULTI:MEDICINE+SCHEDULE"
        assert CLARIFY_MEDICINE not in result.reply
        prompts = llm.agent_prompts()
        assert any("When do I take furosemide?" in prompt for prompt in prompts)
        assert not any("When do I take metoprolol" in prompt for prompt in prompts)


def test_parts_cut_by_the_limit_are_not_dropped_silently():
    extra = ["Can you help with my car insurance?", "Can you book me a taxi?"]
    plan = Plan(
        parts=[
            *TWO_PARTS.parts,
            *(PlanPart(route="OUT_OF_SCOPE", question=q, focus_medicine=None) for q in extra),
        ]
    )
    llm = KeyedLLM(plan=plan, replies=both_answer())

    result = run_question(deps(llm), " ".join([MED_Q, SUM_Q, *extra]))

    assert result.outcome == "answered"
    assert "PLAN_TRUNCATED" in result.failed_checks
    assert result.reply.endswith(PLAN_TRUNCATED_REPLY)


def test_a_part_that_ends_in_code_written_text_is_marked_so():
    # Only the model's words count towards the merged word limit (ADR-0065): a part whose
    # answer was replaced by code's own text (here the fixed "couldn't verify" reply, as a
    # long code-written list would be) must say so to the merge.
    from app.agents.question_graph import build_question_graph
    from tests.agents.test_question_graph import gate_result, make_deps

    question = "How much furosemide do I take?"
    # A condition word the cited passage does not use: the last gate blocks it (ADR-0059).
    blocked = GOOD.replace("in the morning**.", "in the morning** for pneumonia.")
    llm = KeyedLLM(replies={question: [use_tool(), say(blocked)]})
    graph = build_question_graph(
        make_deps(llm, answer_release="model"), part_prefix="part1:", part_lock=threading.Lock()
    )

    final = graph.invoke(
        {
            "question": question,
            "original_question": question,
            "preset_route": "MEDICINE",
            "planned_focus": "furosemide",
            "started": time.monotonic(),
            "gate": gate_result(Tier.GENERAL),
            "tier": Tier.GENERAL,
            "budget": None,
        }
    )

    assert final["reply"] == "I couldn't verify an answer in the original document text."
    assert final["code_written"] is True


def test_a_part_that_fails_twice_with_a_real_database_finishes_instead_of_hanging(db):
    # The fallback step runs under the parts' lock and takes it again for its database read
    # (#100). With a plain Lock that waited on itself forever (overnight review, 2026-12-12).
    from tests.agents.test_question_graph import BAD

    class Originals:
        """Stands in for the retriever's re-check of the original passages."""

        @staticmethod
        def verified_passages(_patient_id):
            return []

    llm = KeyedLLM(
        plan=TWO_PARTS,
        replies={
            MED_Q: [use_tool(), say(BAD), say(BAD)],
            SUM_Q: [use_tool(call_id="t2"), say(VISIT_GOOD)],
        },
    )
    built = deps(llm)
    built = replace(built, tools=replace(built.tools, db=db, search=Originals()))
    done = []
    worker = threading.Thread(
        target=lambda: done.append(run_question(built, QUESTION)), daemon=True
    )

    worker.start()
    worker.join(timeout=30)

    assert done, "the question never finished: the parts deadlocked"
    assert done[0].outcome == "answered"  # the summary part still answers
