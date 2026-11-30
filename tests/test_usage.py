"""Model usage accounting (ADR-0055): what each call used, counted per patient, with no text."""

from datetime import UTC, datetime

import anthropic
import httpx2
import pytest
from sqlmodel import Session, select

from app.agents.question_graph import Route
from app.llm import AnthropicLLM, LLMRefused, LLMResponse, LLMUnavailable, Usage
from app.models import LLMUsage
from app.qa.grounding import GroundingVerdict
from app.usage import MeteredLLM, UsageRecorder, estimate_cost_micro_usd, purpose_of
from app.usage_report import render, summarize
from tests.fakes import FakeLLM
from tests.test_llm import ASK, Reading, Recorder, message, ok, text

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"


def used(input_tokens: int, output_tokens: int) -> Usage:
    return Usage(input_tokens=input_tokens, output_tokens=output_tokens, duration_ms=10)


def reply(value: str) -> LLMResponse:
    return LLMResponse(text=value, tool_calls=[], stop_reason="end_turn", content=[])


def real_llm(recorder: Recorder) -> AnthropicLLM:
    client = anthropic.Anthropic(
        api_key="test-key",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(recorder)),
    )
    return AnthropicLLM("test-key", 5.0, client=client)


# --- the dollar estimate ---


def test_the_estimate_uses_the_listed_price_per_million_tokens():
    # Sonnet 5.5 is $2 in and $10 out per million tokens: 1,000 in + 500 out = $0.007.
    assert estimate_cost_micro_usd(SONNET, used(1_000, 500)) == 7_000
    # Haiku 5.5 is $0.10 and $0.50: 10,000 in + 2,000 out = $0.002.
    assert estimate_cost_micro_usd(HAIKU, used(10_000, 2_000)) == 2_000


def test_a_long_haiku_prompt_costs_the_higher_listed_price():
    assert estimate_cost_micro_usd(HAIKU, used(100_000, 0)) == 10_000  # not over 100,000
    assert estimate_cost_micro_usd(HAIKU, used(100_001, 0)) == 50_000  # $0.50 per million


def test_a_model_with_no_listed_price_has_no_estimate_but_is_still_counted():
    assert estimate_cost_micro_usd("some-other-model", used(5, 5)) is None


# --- why a call was made ---


def test_the_purpose_comes_from_the_shape_of_the_call():
    assert purpose_of(schema=Route, tools=None) == "router"
    assert purpose_of(schema=GroundingVerdict, tools=None) == "support_check"
    assert purpose_of(schema=Reading, tools=None) == "other"
    assert purpose_of(schema=None, tools=[{"name": "x"}]) == "agent"
    assert purpose_of(schema=None, tools=None) == "safety_classifier"


# --- the real wrapper reports what a call used ---


def test_a_text_call_reports_its_tokens_and_time():
    body = {**message([text("Hi.")]), "usage": {"input_tokens": 120, "output_tokens": 45}}
    seen: list[Usage] = []

    real_llm(Recorder(httpx2.Response(200, json=body))).complete(**ASK, on_usage=seen.append)

    assert [(u.input_tokens, u.output_tokens) for u in seen] == [(120, 45)]
    assert seen[0].duration_ms >= 0


def test_a_structured_call_reports_its_tokens_too():
    body = {
        **message([text('{"name": "furosemide", "count": 2}')]),
        "usage": {"input_tokens": 300, "output_tokens": 30},
    }
    seen: list[Usage] = []

    result = real_llm(Recorder(httpx2.Response(200, json=body))).extract(
        model=SONNET, system="Extract.", user="text", schema=Reading, on_usage=seen.append
    )

    assert result == Reading(name="furosemide", count=2)
    assert [(u.input_tokens, u.output_tokens) for u in seen] == [(300, 30)]


def test_a_refused_call_still_used_tokens_so_it_is_still_counted():
    seen: list[Usage] = []

    with pytest.raises(LLMRefused):
        real_llm(ok([text("")], stop_reason="refusal")).complete(**ASK, on_usage=seen.append)

    assert len(seen) == 1


def test_a_call_that_failed_before_an_answer_reports_nothing():
    seen: list[Usage] = []

    with pytest.raises(LLMUnavailable):
        real_llm(Recorder(httpx2.ConnectError("refused"))).complete(**ASK, on_usage=seen.append)

    assert seen == []


def test_a_problem_in_the_counting_never_fails_the_call():
    def broken(_usage: Usage) -> None:
        raise RuntimeError("the counter broke")

    answer = real_llm(ok([text("Hello.")])).complete(**ASK, on_usage=broken)

    assert answer.text == "Hello."


# --- the recorder and the wrapper write rows ---


def metered(db: Session, llm: FakeLLM) -> MeteredLLM:
    return MeteredLLM(llm, UsageRecorder(db.get_bind()), patient_id="patient-a", user_id="user-a")


def rows(db: Session) -> list[LLMUsage]:
    db.expire_all()
    return list(db.exec(select(LLMUsage).order_by(LLMUsage.created_at)).all())


def test_each_call_writes_one_row_with_counts_purpose_cost_and_the_patient(db: Session):
    llm = FakeLLM()
    llm.queue_extraction(Route(route="MEDICINE", rewritten_question="q", focus_medicine=None))

    metered(db, llm).extract(model=HAIKU, system="s", user="u", schema=Route)

    (row,) = rows(db)
    assert (row.patient_id, row.user_id) == ("patient-a", "user-a")
    assert (row.purpose, row.model) == ("router", HAIKU)
    assert (row.input_tokens, row.output_tokens, row.duration_ms) == (100, 20, 5)
    assert row.cost_micro_usd == round(100 * 0.10 + 20 * 0.50)


def test_a_plain_call_is_the_classifier_and_a_call_with_tools_is_the_agent(db: Session):
    llm = FakeLLM()
    llm.queue_reply(reply("TIER 3"))
    llm.queue_reply(reply("done"))
    wrapped = metered(db, llm)

    wrapped.complete(model=HAIKU, system="s", messages=[{"role": "user", "content": "q"}])
    wrapped.complete(
        model=SONNET, system="s", messages=[{"role": "user", "content": "q"}], tools=[{"n": 1}]
    )

    assert [r.purpose for r in rows(db)] == ["safety_classifier", "agent"]


def test_a_row_holds_no_patient_text(db: Session):
    llm = FakeLLM()
    llm.queue_reply(reply("TIER 3"))

    metered(db, llm).complete(
        model=HAIKU, system="SECRET SYSTEM", messages=[{"role": "user", "content": "my chest"}]
    )

    (row,) = rows(db)
    stored = " ".join(str(value) for value in row.model_dump().values()).casefold()
    assert "secret" not in stored and "chest" not in stored
    assert set(LLMUsage.model_fields) == {
        "id",
        "patient_id",
        "user_id",
        "created_at",
        "purpose",
        "model",
        "input_tokens",
        "output_tokens",
        "cost_micro_usd",
        "duration_ms",
    }


def test_a_recording_problem_never_breaks_the_call(db: Session, monkeypatch: pytest.MonkeyPatch):
    llm = FakeLLM()
    llm.queue_reply(reply("TIER 3"))
    wrapped = metered(db, llm)

    def database_down(*_args, **_kwargs):
        raise RuntimeError("db is down")

    monkeypatch.setattr("app.usage.Session", database_down)

    answer = wrapped.complete(model=HAIKU, system="s", messages=[])

    assert answer.text == "TIER 3"


# --- the report ---


def row_of(purpose: str, model: str, input_tokens: int, output_tokens: int, cost, day: int):
    return LLMUsage(
        patient_id="p",
        purpose=purpose,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_micro_usd=cost,
        created_at=datetime(2026, 11, day, 12, tzinfo=UTC),
    )


def test_the_report_adds_up_by_day_purpose_and_model():
    found = [
        row_of("router", HAIKU, 100, 10, 15, 29),
        row_of("router", HAIKU, 200, 20, 30, 30),
        row_of("agent", SONNET, 1000, 100, 3000, 30),
        row_of("other", "mystery", 5, 5, None, 30),
    ]

    totals = summarize(found)

    assert totals["purpose"]["router"] == {
        "calls": 2,
        "input": 300,
        "output": 30,
        "micro_usd": 45,
        "unpriced": 0,
    }
    assert totals["day"]["2026-11-30"]["calls"] == 3
    assert totals["model"]["mystery"]["unpriced"] == 1
    printed = render(found)
    assert "Total: 4 calls, estimated $0.0030" in printed
    assert "no listed price" in printed


def test_an_empty_report_says_so():
    assert render([]) == "No model calls recorded yet."
