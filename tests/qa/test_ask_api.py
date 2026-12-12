from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agents.plan import Plan, PlanPart
from app.agents.question_graph import Route
from app.auth.dependencies import DbSession
from app.auth.session import COOKIE_NAME, hash_token
from app.config import get_settings
from app.documents.changes import EDITED_ITEMS_NOTE
from app.llm import LLMResponse, ToolCall
from app.memory.session import get_session_memory
from app.models import Chunk, PatientAccess, QALog, Role, User
from app.qa.followups import ONE_MEDICINE
from app.qa.retriever import Retriever
from app.qa.routes import ToolClients, get_question_llm, get_retriever, get_tool_clients
from app.safety.messages import TIER1_MESSAGE
from tests.auth.helpers import FakeProvider, sign_in
from tests.documents.test_upload_api import owner
from tests.fakes import FakeLLM
from tests.qa.conftest import other_patient

NO_ANSWER = "Your papers and drug labels here don't answer this. Please ask your pharmacist."


@pytest.fixture(autouse=True)
def pretend_outside(app: FastAPI, llm: FakeLLM):
    """No real model or drug services, and keyword search only: no test needs the internet."""
    get_session_memory.cache_clear()
    app.dependency_overrides[get_question_llm] = lambda: llm
    app.dependency_overrides[get_tool_clients] = lambda: ToolClients(rxnorm=None, openfda=None)

    def keyword_retriever(db: DbSession) -> Retriever:
        return Retriever(db)

    app.dependency_overrides[get_retriever] = keyword_retriever
    yield
    get_session_memory.cache_clear()


def ask(client: TestClient, patient_id: str, question: str = "What is furosemide for?"):
    return client.post(f"/patients/{patient_id}/ask", json={"question": question})


def reply(text: str) -> LLMResponse:
    block = {"type": "text", "text": text}
    return LLMResponse(text=text, tool_calls=[], stop_reason="end_turn", content=[block])


def tool_call(query: str) -> LLMResponse:
    arguments = {"query": query}
    block = {"type": "tool_use", "id": "t1", "name": "search_patient_document", "input": arguments}
    call = ToolCall(id="t1", name="search_patient_document", input=arguments)
    return LLMResponse(text="", tool_calls=[call], stop_reason="tool_use", content=[block])


def script_question(
    llm: FakeLLM,
    answer: str,
    *,
    rewritten: str = "What is furosemide for?",
    focus: str | None = "furosemide",
    ask: str = "OTHER",
    planned: bool = False,
):
    """What the fake model says for one ordinary question: three safety runs, the router's
    reading (ADR-0070), a search, then the answer. (The safety runs take the first three
    replies.) With `planned`, the planner reads it as one part instead (ADR-0065, ADR-0074), so
    the router makes no model call."""
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    if planned:
        part = PlanPart(route="MEDICINE", question=rewritten, focus_medicine=focus, ask=ask)
        llm.queue_extraction(Plan(parts=[part]))
    else:
        llm.queue_extraction(
            Route(route="MEDICINE", rewritten_question=rewritten, focus_medicine=focus, ask=ask)
        )
    llm.queue_reply(tool_call("furosemide"))
    llm.queue_reply(reply(answer))


def cited_answer(db: Session, patient_id: str) -> tuple[str, str]:
    """A good answer that cites a passage which really exists for this patient: (ref, text)."""
    chunks = db.exec(select(Chunk).where(Chunk.patient_id == patient_id)).all()
    ref = next(chunk.ref for chunk in chunks if "furosemide" in chunk.text.casefold())
    text = (
        "<analysis>checked</analysis>\n"
        "Your discharge papers say to take "
        f"**furosemide, 40 mg, once a day in the morning**. [{ref}]\n"
        "<followups>\n- What changed?\n</followups>"
    )
    return ref, text


# --- the answer ---


def test_an_emergency_gets_the_fixed_words_with_no_model_call(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    calls_before = len(llm.calls)

    response = ask(client, confirmed_patient, "my chest hurts really badly")

    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "emergency"
    assert body["answer"] == TIER1_MESSAGE
    assert body["tier"] == 1
    assert body["citations"] == [] and body["followups"] == []
    assert len(llm.calls) == calls_before
    row = db.exec(select(QALog)).one()
    assert (row.tier, row.outcome, row.tool_calls) == (1, "emergency", 0)


def test_a_cited_answer_comes_back_with_its_source_and_a_log_row_without_text(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    ref, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)

    response = ask(client, confirmed_patient, "What dose of furosemide is listed?")

    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "answered" and body["tier"] == 3
    assert [c["id"] for c in body["citations"]] == [ref]
    assert body["citations"][0]["label"].startswith("From your papers, page")
    assert body["followups"] == list(ONE_MEDICINE)  # chosen by code
    assert "<analysis>" not in body["answer"]

    row = db.exec(select(QALog)).one()
    assert (row.task, row.outcome, row.attempts) == ("MEDICINE", "answered", 1)
    assert row.tool_names == '["search_patient_document"]' and row.tool_calls == 1
    assert row.cited_ids == f'["{ref}"]'
    assert row.retrieval_mode == "keyword"
    stored = " ".join(str(value) for value in row.model_dump().values()).casefold()
    assert "furosemide" not in stored and "what is" not in stored  # no question, no answer


def test_a_second_question_can_say_it_and_the_first_one_is_remembered(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)
    ask(client, confirmed_patient, "What is furosemide for?")
    # The router reads "it" from the conversation it is shown (ADR-0070).
    script_question(llm, answer, rewritten="Can I take furosemide at night?", focus="furosemide")

    ask(client, confirmed_patient, "Can I take it at night?")

    second_router_call = [call for call in llm.calls if call.get("schema") is Route][-1]
    assert "What is furosemide for?" in second_router_call["user"]
    assert "<question>\nCan I take it at night?\n</question>" in second_router_call["user"]
    agent = [call for call in llm.calls if call["kind"] == "complete" and call["tools"]][-1]
    assert agent["messages"][0]["content"].startswith("Can I take furosemide at night?")


def test_an_emergency_is_not_remembered(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    ask(client, confirmed_patient, "my chest hurts really badly")
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)

    ask(client, confirmed_patient)

    router_call = [call for call in llm.calls if call.get("schema") is Route][-1]
    assert "<recent_conversation>\n(none)\n</recent_conversation>" in router_call["user"]


def test_two_failed_answers_give_the_fallback_and_a_log_row(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    bad = (
        "Your discharge papers say to take "
        "**furosemide, 40 mg, once a day in the morning**. [D99]"
    )
    # "What is furosemide for?" is a purpose question: with no written purpose, nothing quoted
    # from the papers can stand in for the failed answers.
    script_question(llm, bad, ask="PURPOSE")
    llm.queue_reply(reply(bad))

    body = ask(client, confirmed_patient).json()

    assert body["outcome"] == "fallback"
    assert body["answer"].startswith("I can't answer that safely")
    row = db.exec(select(QALog)).one()
    assert row.outcome == "fallback" and row.attempts == 2
    assert "UNKNOWN_CITATION" in row.validator_checks


# --- who may ask ---


def test_an_aide_may_not_ask_not_even_an_emergency(
    client: TestClient,
    new_client: Callable[[], TestClient],
    provider: FakeProvider,
    confirmed_patient: str,
    db: Session,
):
    aide = new_client()
    sign_in(aide, provider, sub="aide", email="aide@example.com")
    aide_user = db.exec(select(User).where(User.google_sub == "aide")).one()
    db.add(PatientAccess(patient_id=confirmed_patient, user_id=aide_user.id, role=Role.AIDE))
    db.commit()

    response = ask(aide, confirmed_patient, "my chest hurts really badly")

    assert response.status_code == 403  # an aide sees the schedule and gets alerts (ADR-0060)


def test_a_stranger_and_a_signed_out_visitor_are_refused(
    new_client: Callable[[], TestClient], provider: FakeProvider, confirmed_patient: str
):
    assert ask(new_client(), confirmed_patient).status_code == 401
    stranger = new_client()
    sign_in(stranger, provider, sub="stranger", email="s@example.com")

    assert ask(stranger, confirmed_patient).status_code == 404


def test_papers_that_are_not_confirmed_cannot_be_asked_about(
    client: TestClient, provider: FakeProvider
):
    patient_id = owner(client, provider)

    response = ask(client, patient_id)

    assert response.status_code == 404
    assert "not been confirmed" in response.json()["detail"]


@pytest.mark.parametrize("question", ["x" * 501, "   "])
def test_an_empty_or_too_long_question_is_refused_kindly(
    client: TestClient, confirmed_patient: str, question: str
):
    response = ask(client, confirmed_patient, question)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


# --- the two-patient leak test, on the new endpoint (ADR-0031) ---


def test_a_question_never_finds_another_patients_papers(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    other_id = other_patient(db)  # a second patient whose only medicine is warfarin
    theirs = db.exec(select(Chunk).where(Chunk.patient_id == other_id)).all()
    assert any("warfarin" in chunk.text.casefold() for chunk in theirs)
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    llm.queue_extraction(Route(route="MEDICINE", rewritten_question="what is warfarin for"))
    llm.queue_reply(tool_call("warfarin"))
    llm.queue_reply(reply(NO_ANSWER))

    body = ask(client, confirmed_patient, "what is warfarin for").json()

    searched = [call for call in llm.calls if call["kind"] == "complete"][-1]
    returned = searched["messages"][-1]["content"][0]["content"]
    assert "warfarin" not in returned.casefold()  # the tool found nothing of the other patient's
    assert body["outcome"] == "answered"
    assert ask(client, other_id).status_code == 404  # and cannot ask as the other patient either


def without_the_ai_service(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the real, lazy model lookup with no key set, even if the developer has one."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    get_settings.cache_clear()
    del app.dependency_overrides[get_question_llm]


def test_a_keyword_emergency_gets_its_fixed_text_even_when_the_ai_service_is_not_set_up(
    app: FastAPI, client: TestClient, confirmed_patient: str, monkeypatch: pytest.MonkeyPatch
):
    without_the_ai_service(app, monkeypatch)

    response = ask(client, confirmed_patient, "my chest hurts really badly")

    assert response.status_code == 200
    assert response.json()["answer"] == TIER1_MESSAGE


def test_an_ordinary_question_without_the_ai_service_gets_the_safe_fallback(
    app: FastAPI, client: TestClient, confirmed_patient: str, monkeypatch: pytest.MonkeyPatch
):
    without_the_ai_service(app, monkeypatch)

    body = ask(client, confirmed_patient).json()

    assert body["outcome"] == "fallback"
    assert body["tier"] == 2  # the gate could not run its classifier, so it chose the safer tier


# --- F3: a possible emergency gets the 911 words before any refusal ---

LONG_EMERGENCY = "my chest hurts really badly. " + "I have been resting at home. " * 30


def test_an_emergency_gets_the_911_words_even_when_the_papers_are_not_confirmed(
    client: TestClient, provider: FakeProvider, llm: FakeLLM, db: Session
):
    patient_id = owner(client, provider)  # signed in, nothing confirmed yet
    calls_before = len(llm.calls)

    response = ask(client, patient_id, "my chest hurts really badly")

    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "emergency" and body["tier"] == 1
    assert body["answer"] == TIER1_MESSAGE
    assert body["citations"] == [] and body["followups"] == []
    assert len(llm.calls) == calls_before  # no model was asked
    row = db.exec(select(QALog)).one()
    assert row.patient_id == patient_id
    assert (row.tier, row.decided_by, row.task, row.outcome, row.tool_calls) == (
        1,
        "rules",
        "NONE",
        "emergency",
        0,
    )
    session_key = hash_token(client.cookies.get(COOKIE_NAME))
    assert get_session_memory().recall(session_key, patient_id).turns == ()  # nothing remembered


def test_a_long_emergency_gets_the_911_words_not_a_length_refusal(
    client: TestClient, confirmed_patient: str, llm: FakeLLM
):
    assert len(LONG_EMERGENCY) > get_settings().max_question_chars
    calls_before = len(llm.calls)  # the fixture's own document reading is already in there

    response = ask(client, confirmed_patient, LONG_EMERGENCY)

    assert response.status_code == 200
    assert response.json()["answer"] == TIER1_MESSAGE
    assert len(llm.calls) == calls_before


def test_a_long_emergency_before_confirming_also_gets_the_911_words(
    client: TestClient, provider: FakeProvider
):
    patient_id = owner(client, provider)

    response = ask(client, patient_id, LONG_EMERGENCY)

    assert response.status_code == 200
    assert response.json()["outcome"] == "emergency"


def test_an_ordinary_question_before_confirming_is_still_refused_with_404(
    client: TestClient, provider: FakeProvider, db: Session
):
    patient_id = owner(client, provider)

    response = ask(client, patient_id, "x" * 600)

    assert response.status_code == 404
    assert db.exec(select(QALog)).all() == []  # a refusal writes no row, as before


def unreadable_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(db: Session, patient_id: str):
        raise RuntimeError("the saved profile could not be read")

    monkeypatch.setattr("app.qa.routes.load_confirmed_profile", broken)


def test_an_emergency_gets_the_911_words_even_when_the_profile_cannot_be_read(
    client: TestClient,
    confirmed_patient: str,
    llm: FakeLLM,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    unreadable_profile(monkeypatch)
    calls_before = len(llm.calls)

    response = ask(client, confirmed_patient, "my chest hurts really badly")

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == TIER1_MESSAGE
    assert (body["outcome"], body["tier"]) == ("emergency", 1)
    assert len(llm.calls) == calls_before  # no model was asked
    assert db.exec(select(QALog)).one().outcome == "emergency"


def test_an_ordinary_question_gets_a_plain_503_not_a_500_when_the_profile_cannot_be_read(
    client: TestClient,
    confirmed_patient: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    unreadable_profile(monkeypatch)

    response = ask(client, confirmed_patient)

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "911" in detail and "care team" in detail and "pharmacist" in detail
    # The failure is recorded (never swallowed), with the patient's ID and no question text.
    errors = [r for r in caplog.records if r.levelname == "ERROR" and r.name == "app.qa.routes"]
    assert len(errors) == 1 and confirmed_patient in errors[0].getMessage()


# --- F3: a prompt or the profile text that cannot be prepared must not stop the 911 words ---

# Nothing in the red-flag list matches this, so only the model classifier can call it an emergency.
CLASSIFIER_ONLY_EMERGENCY = "Everything feels wrong and I am really scared"

BREAKS = {
    "answer prompt": ("app.qa.routes.load_answer_prompt", FileNotFoundError("prompt file missing")),
    "router prompt": ("app.qa.routes.load_prompt", FileNotFoundError("prompt file missing")),
    "profile text": ("app.qa.routes.render_profile_text", RuntimeError("cannot render")),
}


def break_preparation(monkeypatch: pytest.MonkeyPatch, which: str) -> None:
    target, error = BREAKS[which]

    def broken(*args, **kwargs):
        raise error

    monkeypatch.setattr(target, broken)


def queue_readings(llm: FakeLLM, tier: str) -> None:
    for _ in range(3):
        llm.queue_reply(reply(tier))


def test_the_test_question_really_is_not_in_the_red_flag_list():
    from app.safety.context import PatientSafetyContext
    from app.safety.rules import Tier, apply_rules

    assert apply_rules(CLASSIFIER_ONLY_EMERGENCY, PatientSafetyContext()).tier != Tier.EMERGENCY


@pytest.mark.parametrize("which", BREAKS)
def test_an_emergency_only_the_classifier_sees_still_gets_the_911_words(
    client: TestClient,
    confirmed_patient: str,
    llm: FakeLLM,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    which: str,
):
    break_preparation(monkeypatch, which)
    queue_readings(llm, "TIER 1")
    calls_before = len(llm.calls)

    response = ask(client, confirmed_patient, CLASSIFIER_ONLY_EMERGENCY)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == TIER1_MESSAGE
    assert (body["outcome"], body["tier"]) == ("emergency", 1)
    assert [c["kind"] for c in llm.calls[calls_before:]] == ["complete"] * 3  # only the readings
    assert db.exec(select(QALog)).one().outcome == "emergency"


@pytest.mark.parametrize("which", BREAKS)
def test_an_ordinary_question_gets_a_plain_503_not_a_500_when_it_cannot_be_prepared(
    client: TestClient,
    confirmed_patient: str,
    llm: FakeLLM,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    which: str,
):
    break_preparation(monkeypatch, which)
    queue_readings(llm, "TIER 3")

    response = ask(client, confirmed_patient)

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "911" in detail and "care team" in detail and "pharmacist" in detail
    errors = [r for r in caplog.records if r.levelname == "ERROR" and r.name == "app.qa.routes"]
    assert len(errors) == 1 and confirmed_patient in errors[0].getMessage()


def test_if_the_gate_itself_fails_then_the_patient_still_gets_the_plain_503(
    client: TestClient, confirmed_patient: str, monkeypatch: pytest.MonkeyPatch
):
    break_preparation(monkeypatch, "answer prompt")

    def failing_gate(*args, **kwargs):
        raise RuntimeError("gate failed")

    monkeypatch.setattr("app.qa.routes.run_gate", failing_gate)

    response = ask(client, confirmed_patient, CLASSIFIER_ONLY_EMERGENCY)

    assert response.status_code == 503 and "911" in response.json()["detail"]


def test_a_keyword_emergency_still_skips_the_gate_and_the_prompts_entirely(
    client: TestClient,
    confirmed_patient: str,
    llm: FakeLLM,
    monkeypatch: pytest.MonkeyPatch,
):
    break_preparation(monkeypatch, "answer prompt")
    calls_before = len(llm.calls)

    body = ask(client, confirmed_patient, "my chest hurts really badly").json()

    assert body["answer"] == TIER1_MESSAGE
    assert len(llm.calls) == calls_before


def test_nothing_is_remembered_from_a_question_that_could_not_be_prepared(
    client: TestClient,
    confirmed_patient: str,
    llm: FakeLLM,
    monkeypatch: pytest.MonkeyPatch,
):
    break_preparation(monkeypatch, "router prompt")
    queue_readings(llm, "TIER 3")

    ask(client, confirmed_patient)

    session_key = hash_token(client.cookies.get(COOKIE_NAME))
    assert get_session_memory().recall(session_key, confirmed_patient).turns == ()


def test_a_stranger_still_gets_404_for_an_emergency_question(
    new_client: Callable[[], TestClient], provider: FakeProvider, confirmed_patient: str
):
    stranger = new_client()
    sign_in(stranger, provider, sub="stranger", email="s@example.com")

    assert ask(stranger, confirmed_patient, "my chest hurts really badly").status_code == 404


def test_an_edited_dose_is_used_but_never_attributed_to_the_papers(client, db, ready, llm):
    from app.tools import ToolContext, default_registry
    from tests.documents.test_upload_api import decide_all

    patient_id, extraction = ready
    item = next(
        i
        for i in extraction["items"]
        if i["data"].get("name_as_written") == "metoprolol succinate ER"
    )
    edited = {**item["data"], "dose": "37 mg"}
    confirmed = client.put(
        f"/patients/{patient_id}/profile",
        json=decide_all(extraction, **{item["id"]: {"data": edited}}),
    )
    assert confirmed.status_code == 200
    # Ask goes on (ADR-0066). The model claims the papers say the patient's own 37 mg: that
    # false attribution must not pass, whatever the patient entered.
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    llm.queue_extraction(
        Route(route="MEDICINE", rewritten_question="What dose of metoprolol is listed?")
    )
    llm.queue_reply(tool_call("metoprolol"))
    llm.queue_reply(reply("Your discharge papers say metoprolol is 37 mg. [D1]"))
    llm.queue_reply(reply("Your discharge papers say metoprolol is 37 mg. [D1]"))
    body = ask(client, patient_id, "What dose of metoprolol is listed?").json()

    assert body["outcome"] != "conflict"
    assert EDITED_ITEMS_NOTE not in body["answer"]  # the edit is used, not set aside (ADR-0075)
    shown = body["answer"] + str(body["evidence"]) + str(body["citations"])
    assert "37 mg" not in shown  # never released as something the papers say
    assert "25 mg" not in shown  # nor the papers' value the patient replaced
    result = default_registry().run(
        "get_confirmed_medicines", {}, ToolContext(db=db, patient_id=patient_id)
    )
    # The patient's own value is what the app now works with (ADR-0075).
    assert "37 mg" in str(result) and "25 mg" not in str(result)
    row = db.exec(select(QALog).where(QALog.patient_id == patient_id)).one()
    assert "37 mg" not in str(row.model_dump()) and "25 mg" not in str(row.model_dump())
    session_key = hash_token(client.cookies.get(COOKIE_NAME))
    assert get_session_memory().recall(session_key, patient_id).turns == ()
    emergency = ask(client, patient_id, "my chest hurts really badly").json()
    assert emergency["outcome"] == "emergency" and emergency["answer"] == TIER1_MESSAGE


@pytest.mark.parametrize(
    "wording",
    [
        "Your discharge papers say metoprolol succinate extended-release is 25 mg, "
        "once daily in the evening.",
        "Your papers say to take metoprolol 25 mg once a day: in the evening.",
    ],
)
def test_a_plain_cited_medicine_answer_is_not_rejected_for_its_name_or_colon(
    client, db, confirmed_patient, llm, wording
):
    passages = Retriever(db).search(confirmed_patient, "metoprolol", 4)
    ref = next(p.id for p in passages if "metoprolol" in p.text.casefold() and "25 mg" in p.text)
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    llm.queue_extraction(
        Route(route="MEDICINE", rewritten_question="What dose of metoprolol is listed?")
    )
    llm.queue_reply(tool_call("metoprolol"))
    llm.queue_reply(reply(f"{wording} [{ref}]"))

    response = ask(client, confirmed_patient, "What dose of metoprolol is listed?")

    assert response.status_code == 200
    assert response.json()["outcome"] == "answered"
    row = db.exec(select(QALog).where(QALog.patient_id == confirmed_patient)).one()
    assert row.attempts == 1 and row.validator_checks == "[]"


def test_the_answer_lists_the_steps_that_answered_it(client, db, confirmed_patient, llm):
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)

    body = ask(client, confirmed_patient).json()

    assert body["outcome"] == "answered"
    assert body["agents"] == ["Safety check", "Planner", "Medication agent"]


def test_an_emergency_lists_no_steps(client, confirmed_patient):
    body = ask(client, confirmed_patient, "I have crushing chest pain").json()

    assert body["tier"] == 1 and body["agents"] == []
