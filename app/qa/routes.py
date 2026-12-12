"""POST /patients/{id}/ask: one question in, one cited answer out (ADR-0035, ADR-0036).

An owner or an aide may ask (ADR-0032). The route only checks who is asking, loads what the
graph needs and writes one QALog row; the decisions are made in app/agents/question_graph.py.
This is a plain `def`, so FastAPI runs it in a worker thread, which is where the safety
gate wants to run (ADR-0041).
"""

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.engine import Engine

from app.agents.plan import orchestrator_on
from app.agents.question_graph import (
    ALL_AGENT_TOOLS,
    Citation,
    QuestionDeps,
    QuestionResult,
    run_question,
)
from app.agents.trail import agent_trail
from app.alerts.mailer import get_mailer
from app.alerts.policy import ALERT_EMERGENCY, alert_tier
from app.alerts.service import deliver_alerts
from app.auth.dependencies import AppSettings, CurrentUser, DbSession, require_access
from app.auth.session import COOKIE_NAME, hash_token
from app.config import Settings
from app.deadline import DeadlineLLM
from app.diet.guidance import DIET_TOPIC_QUESTION
from app.documents.deps import get_job_runner
from app.enrichment.openfda import OpenFdaClient
from app.enrichment.rxnorm import RxNormClient
from app.jobs.runner import JobRunner
from app.llm import LLM, LLMResponse, get_llm
from app.memory.session import SessionMemory, get_session_memory
from app.models import PatientAccess, QALog, Role
from app.prompts import load_prompt
from app.qa.answer_text import plain_text
from app.qa.ask_limit import AskLimit, busy_reply, get_ask_limit
from app.qa.excerpts import Evidence
from app.qa.factory import build_openfda_client, build_retriever
from app.qa.profile_text import render_profile_text
from app.qa.prompts import (
    diet_agent_on,
    label_explainer_prompt,
    load_answer_prompt,
    router_prompt_file,
    specialist_templates,
)
from app.qa.retriever import Retriever
from app.safety.context import PatientSafetyContext, safety_context
from app.safety.gate import run_gate
from app.safety.messages import TIER1_MESSAGE
from app.safety.rules import Tier, apply_rules
from app.summary.profile import load_confirmed_profile
from app.tools import ToolContext, default_registry
from app.tracing import TraceBuffer, flush, get_trace, trace_step
from app.tracing_llm import TracingLLM
from app.usage import MeteredLLM, UsageRecorder

logger = logging.getLogger(__name__)

router = APIRouter()

# Only the patient asks (ADR-0060): an aide sees the schedule and gets alerts, nothing more.
Asker = Annotated[PatientAccess, Depends(require_access(Role.OWNER))]


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The real limit is Settings.max_question_chars; this only stops an absurd request early.
    question: str = Field(min_length=1, max_length=5000)
    # A fixed question the app sends for one of its own pages (ADR-0073): "diet" is the
    # Recommendations page's dietary choices. The server then asks its own words, not these.
    topic: Literal["diet"] | None = None


class AskOut(BaseModel):
    answer: str  # with its [D1] / [L1] tags still in it; the UI turns them into small labels
    followups: list[str]
    citations: list[Citation]
    # The original passages the answer rests on, shown beneath it (ADR-0059).
    evidence: list[Evidence] = []
    tier: Literal[1, 2, 3]
    outcome: str
    # Which steps answered, in plain words: the safety check, the planner, each agent (written
    # by code from the route; empty for an emergency).
    agents: list[str] = []


@dataclass(frozen=True)
class ToolClients:
    """The outside services the tools may call. Tests replace this with pretend ones."""

    rxnorm: RxNormClient | None
    openfda: OpenFdaClient | None


class LazyLLM:
    """Looks up the real model only when something calls it.

    A question the keyword rules already know is an emergency must still get its fixed 911 text
    when the AI service is not set up or is down, so the model is not a requirement of the
    request. If it is unavailable when called, the gate counts that as Tier 2, the router sends
    the question to the agent, and the agent's step ends in the safe fallback.
    """

    def complete(self, **kwargs: Any) -> LLMResponse:
        return get_llm().complete(**kwargs)

    def extract(self, **kwargs: Any) -> Any:
        return get_llm().extract(**kwargs)


def get_question_llm() -> LLM:
    return LazyLLM()


def get_tool_clients(settings: AppSettings) -> ToolClients:
    # Only the FDA label, and only for a plain purpose question the papers do not answer
    # (ADR-0048). The RxNorm tool stays off in Ask.
    return ToolClients(rxnorm=None, openfda=build_openfda_client(settings))


def get_retriever(db: DbSession, settings: AppSettings) -> Retriever:
    return build_retriever(db, settings)


def _log_row(patient_id: str, user_id: str, result: QuestionResult) -> QALog:
    """IDs, names, counts and timings only. Never the question or the answer (ADR-0031)."""
    return QALog(
        patient_id=patient_id,
        user_id=user_id,
        tier=result.tier,
        decided_by=result.decided_by,
        task=result.task,
        outcome=result.outcome,
        cited_ids=json.dumps([c.id for c in result.citations]),
        tool_names=json.dumps(result.tool_names),
        tool_calls=len(result.tool_names),
        validator_checks=json.dumps(result.failed_checks),
        attempts=result.attempts,
        retrieval_mode=result.retrieval_mode,
        gate_ms=result.gate_ms,
        total_ms=result.total_ms,
    )


def _emergency_result(gate_ms: int) -> QuestionResult:
    """The same result the graph's emergency step gives, for an emergency found before the graph."""
    return QuestionResult(
        reply=TIER1_MESSAGE,
        followups=[],
        citations=[],
        outcome="emergency",
        tier=int(Tier.EMERGENCY),
        decided_by="rules",
        task="NONE",
        focus_medicine=None,
        tool_names=[],
        failed_checks=[],
        attempts=0,
        retrieval_mode="",
        fallback_reason=None,
        gate_ms=gate_ms,
        total_ms=gate_ms,
    )


COULD_NOT_READ_PAPERS = (
    "AfterCare could not read your papers just now. If this might be an emergency, "
    "call 911. Otherwise please try again, or ask your care team or your pharmacist."
)
COULD_NOT_ANSWER = (
    "AfterCare could not answer just now. If this might be an emergency, call 911. "
    "Otherwise please try again, or ask your care team or your pharmacist."
)


def _gate_says_emergency(
    question: str, context: PatientSafetyContext, llm: LLM, settings: Settings
) -> bool:
    """Run only the safety gate. If it cannot run, say no emergency: the caller then gives the
    plain message that points to 911, which is the safer failure than a 500."""
    try:
        return run_gate(question, context, llm=llm, settings=settings).tier == Tier.EMERGENCY
    except Exception:
        logger.exception("The safety gate failed while the question could not be prepared")
        return False


def _alert_aides(
    runner: JobRunner, db: DbSession, settings: Settings, patient_id: str, tier: int | None
) -> None:
    """Tell the aides the patient chose to tell, after the patient has been answered (ADR-0060).

    A background job on the bounded queue. A full queue, or any error, skips the alert and changes
    nothing the patient sees."""
    if tier is None:
        return
    try:
        if not runner.has_room():
            return
        send = partial(
            deliver_alerts, db.get_bind(), settings, get_mailer(settings), patient_id, tier
        )
        runner.submit(partial(_traced_alert, db.get_bind(), send, get_trace()))
    except Exception as error:  # noqa: BLE001  (an alert problem must never reach the patient)
        logger.warning(
            "could not queue an alert for patient %s: %s", patient_id, type(error).__name__
        )


def _traced_alert(engine: Engine, send: Callable[[], None], trace: TraceBuffer | None) -> None:
    """Send the alerts as an `alert_email` step of the question that caused them (ADR-0064).
    The request's own trace is written by then, so this step is written on its own."""
    if trace is None:
        send()
        return
    try:
        with trace_step("alert_email", buffer=trace):
            send()
    finally:
        flush(engine, trace, http_status=None, total_ms=None, write_request=False)


def _emergency_answer(db: DbSession, patient_id: str, user: CurrentUser, begun: float) -> AskOut:
    """The fixed 911 words, logged by ID only. Nothing is remembered."""
    emergency = _emergency_result(int((time.monotonic() - begun) * 1000))
    db.add(_log_row(patient_id, user.id, emergency))
    db.commit()
    return AskOut(
        answer=emergency.reply,
        followups=[],
        citations=[],
        tier=emergency.tier,
        outcome=emergency.outcome,
    )


@router.post("/patients/{patient_id}/ask", response_model=AskOut)
def ask(
    patient_id: str,
    body: AskIn,
    request: Request,
    _access: Asker,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    llm: Annotated[LLM, Depends(get_question_llm)],
    clients: Annotated[ToolClients, Depends(get_tool_clients)],
    retriever: Annotated[Retriever, Depends(get_retriever)],
    memory: Annotated[SessionMemory, Depends(get_session_memory)],
    runner: Annotated[JobRunner, Depends(get_job_runner)],
    limit: Annotated[AskLimit, Depends(get_ask_limit)],
) -> AskOut:
    # Every model call for this question, including the safety classifier, is counted (ADR-0055)
    # and must end by the question's deadline (ADR-0058).
    metered = MeteredLLM(llm, UsageRecorder(db.get_bind()), patient_id=patient_id, user_id=user.id)
    llm = DeadlineLLM(metered, time.monotonic() + settings.question_deadline_seconds)
    trace = get_trace()
    if trace is not None:
        llm = TracingLLM(llm, trace)  # each call is one step (ADR-0064)
    profile_unreadable = False
    try:
        profile = load_confirmed_profile(db, patient_id)
    except Exception:
        # A profile that cannot be read must not stop the emergency check below (security
        # review F3). IDs only in the log: never patient text.
        logger.exception("Could not load the confirmed profile for patient %s", patient_id)
        db.rollback()
        profile = None
        profile_unreadable = True
    # A possible emergency gets the fixed 911 words before any refusal below (an unconfirmed
    # profile, a long question). Without a profile only the shared red-flag list can apply.
    begun = time.monotonic()
    context = safety_context(profile) if profile is not None else PatientSafetyContext()
    with trace_step("safety_rules"):
        keyword_emergency = apply_rules(body.question, context).tier == Tier.EMERGENCY
    if keyword_emergency:
        if trace is not None:
            trace.outcome = "emergency"
        answer = _emergency_answer(db, patient_id, user, begun)
        _alert_aides(runner, db, settings, patient_id, ALERT_EMERGENCY)
        return answer
    if profile_unreadable:
        raise HTTPException(status_code=503, detail=COULD_NOT_READ_PAPERS)
    if profile is None:
        raise HTTPException(status_code=404, detail="The papers have not been confirmed yet")
    question = body.question.strip()
    preset_route = None
    if body.topic == "diet":
        if not diet_agent_on(settings):
            raise HTTPException(status_code=404, detail="Dietary choices are not switched on.")
        question, preset_route = DIET_TOPIC_QUESTION, "DIET"
    if not question:
        raise HTTPException(status_code=422, detail="Please type a question.")
    if len(question) > settings.max_question_chars:
        raise HTTPException(
            status_code=422,
            detail=f"Please keep your question under {settings.max_question_chars} characters.",
        )

    # The limit is checked only now: the keyword emergency rules above always run first, so a
    # keyword emergency gets the 911 words even when Ask is full (ADR-0064).
    entered = limit.try_enter()
    if not entered:
        with trace_step("ask_limit") as slot_step:
            slot_step.status = "skipped"
        if trace is not None:
            trace.error_category = "busy"
        raise HTTPException(status_code=503, detail=busy_reply(profile))
    try:
        # Recorded inside the try, so even a failure here gives the slot back.
        with trace_step("ask_limit"):
            pass
        session_key = hash_token(request.cookies.get(COOKIE_NAME, ""))
        try:
            deps = QuestionDeps(
                llm=llm,
                settings=settings,
                profile=profile,
                profile_text=render_profile_text(profile),
                answer_template=load_answer_prompt(settings.answer_prompt_version),
                router_prompt=load_prompt(router_prompt_file(settings)),
                registry=default_registry().only(ALL_AGENT_TOOLS),
                tools=ToolContext(
                    db=db,
                    # Fixed by the server: the model cannot ask for anyone else.
                    patient_id=patient_id,
                    rxnorm=clients.rxnorm,
                    openfda=clients.openfda,
                    search=retriever,
                    label_lookup_seconds=settings.label_lookup_seconds,
                ),
                gate=lambda text: run_gate(text, context, llm=llm, settings=settings),
                recall=memory.recall(session_key, patient_id),
                label_explainer_prompt=label_explainer_prompt(settings),
                **specialist_templates(settings),
            )
        except Exception:
            # A missing or broken prompt, or a profile that cannot be turned into text, must not
            # stop a possible emergency from getting its 911 words (security review F3). The gate
            # needs none of these, so it still runs. IDs only in the log: never patient text.
            logger.exception("Could not prepare the question for patient %s", patient_id)
            if _gate_says_emergency(question, context, llm, settings):
                if trace is not None:
                    trace.outcome = "emergency"
                answer = _emergency_answer(db, patient_id, user, begun)
                _alert_aides(runner, db, settings, patient_id, ALERT_EMERGENCY)
                return answer
            raise HTTPException(status_code=503, detail=COULD_NOT_ANSWER) from None
        result = run_question(deps, question, preset_route=preset_route)
        if trace is not None:
            trace.outcome = result.outcome

        if result.outcome in ("answered", "redirect", "out_of_scope"):
            # An emergency or a failed answer is never remembered: memory is ignored on the
            # urgent path (ADR-0029), and a refused answer is not a fact.
            memory.remember(
                session_key, patient_id, question, plain_text(result.reply), result.focus_medicine
            )

        db.add(_log_row(patient_id, user.id, result))
        db.commit()
        _alert_aides(
            runner, db, settings, patient_id, alert_tier(result.outcome, result.tier, result.gate)
        )
        planned = orchestrator_on(settings) and preset_route is None and result.tier == Tier.GENERAL
        return AskOut(
            answer=result.reply,
            followups=result.followups,
            citations=result.citations,
            evidence=result.evidence,
            tier=result.tier,
            outcome=result.outcome,
            agents=agent_trail(task=result.task, outcome=result.outcome, planned=planned),
        )
    finally:
        limit.leave()
