"""The patient's own schedule as a source, "From your schedule" (ADR-0076).

"What do I take today?" used to end in "I can't answer that safely": the schedule agent could
cite only the papers, never the schedule code built from them and the patient's reminder times.
"""

from dataclasses import replace
from datetime import date

from app.agents.question_graph import run_question
from app.llm import LLMResponse, ToolCall
from app.qa.excerpts import release_answer
from app.qa.grounding import SCHEDULE_SUPPORT_PROMPT, check_paper_support
from app.qa.sources import SCHEDULE, SCHEDULE_SOURCE_ID, SourceBook
from app.safety.rules import Tier
from app.summary.schedule import DoseTime, FollowUpLine, MedicineLine, Slot
from app.tools.profile_tools import ScheduleAnswer, schedule_summary
from app.tools.registry import NoInput, Tool, ToolContext, ToolRegistry
from tests.agents.test_question_graph import (
    agent_calls,
    make_deps,
    route,
    say,
    scripted,
)
from tests.agents.test_specialist_agents import ALL_TOOLS, SCHEDULE_PROMPT, SUMMARY_PROMPT
from tests.auth.helpers import make_settings
from tests.fakes import FakeLLM
from tests.summary.helpers import confirmed

TODAY = date(2026, 12, 12)


def medicine(name: str, dose: str, how_often: str, end: date | None = None) -> MedicineLine:
    return MedicineLine(
        name=name,
        other_names=[],
        dose=dose,
        how_often=how_often,
        status="CONTINUED",
        end_date=end,
        source_page=1,
    )


def answer_for_today() -> ScheduleAnswer:
    bedtime = DoseTime(
        slot=Slot.BEDTIME,
        label="Bedtime",
        time="21:00",
        medicines=[medicine("Atorvastatin", "40 mg", "at bedtime")],
    )
    morning = DoseTime(
        slot=Slot.MORNING,
        label="Morning",
        time="08:00",
        medicines=[medicine("Prednisone", "40 mg", "daily", end=date(2026, 12, 17))],
    )
    visit = FollowUpLine(
        what="Pulmonary clinic follow-up",
        when="03/18/2026 @ 1400",
        with_whom="Dr. A. Reyes",
        kind="booked_time",
        papers_date=date(2027, 3, 18),
        papers_time="14:00",
        status=None,
        date=date(2027, 3, 18),
        time="14:00",
        call_on=None,
        chosen=False,
        in_calendar=True,
        source_page=2,
    )
    return ScheduleAnswer(
        daily=[morning, bedtime],
        needs_timing=[medicine("Tiotropium", "18 mcg", "inhale daily")],
        as_needed=[medicine("Albuterol", "90 mcg", "every 4 hours as needed")],
        stopped=[],
        finished=[],
        needs_last_day=[],
        follow_ups=[visit],
    )


SUMMARY = schedule_summary(answer_for_today(), TODAY)


def test_the_summary_says_the_schedule_in_plain_sentences():
    lines = SUMMARY.splitlines()

    assert lines[0] == (
        "Today is Saturday, December 12, 2026. This is the patient's own schedule in AfterCare."
    )
    assert (
        "Every day at 8:00 AM (morning): Prednisone 40 mg, daily, last day Thursday, "
        "December 17, 2026."
    ) in lines
    assert "Every day at 9:00 PM (bedtime): Atorvastatin 40 mg, at bedtime." in lines
    assert "Only when needed, no set time: Albuterol 90 mcg, every 4 hours as needed." in lines
    assert "No reminder time chosen yet: Tiotropium 18 mcg, inhale daily." in lines
    assert (
        "Visit: Pulmonary clinic follow-up, Thursday, March 18, 2027 at 2:00 PM with Dr. A. Reyes."
    ) in lines


def book() -> SourceBook:
    sources = SourceBook()
    sources.add_tool_result(
        "get_schedule",
        {
            "ok": True,
            "data": answer_for_today()
            .model_copy(update={"summary": SUMMARY})
            .model_dump(mode="json"),
        },
    )
    return sources


def test_the_schedule_becomes_a_source_named_s1():
    sources = book()

    assert sources.texts[SCHEDULE_SOURCE_ID] == SUMMARY
    assert sources.meta[SCHEDULE_SOURCE_ID]["kind"] == SCHEDULE


def release(draft: str, sources: SourceBook):
    return release_answer(
        draft,
        question="What do I take today?",
        sources=sources,
        profile=confirmed(),
        tier=Tier.GENERAL,
        ask="OTHER",
    )


def test_a_schedule_sentence_is_released_with_its_tag():
    answer = release("Your schedule has Atorvastatin 40 mg at 9:00 PM every day. [S1]", book())

    assert not answer.blocked and answer.cited == ["S1"] and answer.evidence == []


def test_a_schedule_sentence_may_not_add_a_condition():
    answer = release(
        "Your schedule has Atorvastatin 40 mg at 9:00 PM for your cholesterol. [S1]", book()
    )

    assert answer.blocked


def test_the_schedule_cannot_be_cited_unless_the_agent_read_it():
    answer = release("Your schedule has Atorvastatin at 9:00 PM. [S1]", SourceBook())

    assert answer.blocked


def test_the_claims_check_judges_a_schedule_sentence_against_the_schedule():
    llm = FakeLLM()
    result = check_paper_support(
        "Your schedule has Atorvastatin 40 mg at 9:00 PM every day. [S1]",
        profile=confirmed(),
        retrieved={"S1": SUMMARY},
        llm=llm,
        settings=make_settings(),
        schedule_ids=frozenset({"S1"}),
    )

    assert result.passed
    request = llm.calls[0]["user"]
    assert '"schedule_passages"' in request and '"paper_passages": {}' in request
    assert llm.calls[0]["system"].startswith("You check whether")
    assert "schedule_passages" in llm.calls[0]["system"]
    assert SCHEDULE_SUPPORT_PROMPT.endswith("v3.txt")


def test_what_do_i_take_today_is_answered_from_the_schedule():
    def schedule_tool(_context: ToolContext, _arguments: NoInput) -> ScheduleAnswer:
        return answer_for_today().model_copy(update={"summary": SUMMARY})

    registry = ToolRegistry(
        [
            *(ALL_TOOLS.only(n for n in ALL_TOOLS.names if n != "get_schedule")._tools.values()),
            Tool("get_schedule", "Schedule.", NoInput, schedule_tool),
        ]
    )
    read_schedule = LLMResponse(
        text="",
        tool_calls=[ToolCall(id="t1", name="get_schedule", input={})],
        stop_reason="tool_use",
        content=[{"type": "tool_use", "id": "t1", "name": "get_schedule", "input": {}}],
    )
    reply = (
        "Your schedule has Prednisone 40 mg at 8:00 AM and Atorvastatin 40 mg at 9:00 PM "
        "every day. [S1]"
    )
    llm = scripted(
        routes=[route("SCHEDULE", "What do I take today?", None)],
        replies=[read_schedule, say(reply)],
    )
    deps = replace(
        make_deps(llm, answer_release="model"),
        registry=registry,
        summary_template=SUMMARY_PROMPT,
        schedule_template=SCHEDULE_PROMPT,
    )

    result = run_question(deps, "What do I take today?")

    assert result.outcome == "answered", result.failed_checks
    assert result.reply.startswith(reply)
    assert [(c.id, c.kind, c.label) for c in result.citations] == [
        ("S1", "schedule", "From your schedule")
    ]
    assert agent_calls(llm)[0]["system"].startswith("You are AfterCare's schedule agent.")


def test_the_papers_abbreviations_are_spelled_out_so_plain_words_stay_backed():
    answer = answer_for_today().model_copy(
        update={"as_needed": [medicine("Albuterol HFA", "90 mcg", "every 4 hours for wheeze/SOB")]}
    )
    summary = schedule_summary(answer, TODAY)

    assert summary.splitlines()[-1] == (
        "SOB means shortness of breath (MedlinePlus abbreviation key)."
    )
    sources = SourceBook()
    sources.add_tool_result(
        "get_schedule",
        {
            "ok": True,
            "data": answer.model_copy(update={"summary": summary}).model_dump(mode="json"),
        },
    )
    released = release(
        "Your schedule has Albuterol HFA 90 mcg every 4 hours for wheezing or shortness of "
        "breath. [S1]",
        sources,
    )
    assert not released.blocked
    assert "SOB means" not in SUMMARY  # only when the papers use it
