"""Workflow 2: one question in, one safe, cited answer out (ADR-0035, ADR-0036).

    safety_gate -> (Tier 1: fixed 911 text, end)
                -> load_context -> router -> (schedule or out of scope: a fixed reply, end)
                -> agent <-> tools   (the ReAct loop: the model asks for a tool, we run it, repeat)
                -> validators -> (pass: finalize) (fail once: retry) (fail twice: fallback)

The safety gate and the validators are nodes WE wire in. The agent's tool list never contains
them, so no model can decide to bypass a safety check (ADR-0004). Fixed source-list, purpose and
clarification replies have code-owned checks and do not use generated clinical prose. Every
limit (6 tool calls, 30 seconds, a failed model call, two failed answers) ends in the safe
fallback message. Nodes are plain functions that take state and return what they add, so each
one can be tested without the graph.

Nothing in the result or in the logs holds patient text except the answer the patient is meant
to read (ADR-0031).
"""

import contextlib
import contextvars
import json
import logging
import threading
import time
import traceback
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field

from app.agents.merge import PartResult, merge_parts
from app.agents.plan import Plan, PlanPart, ToolBudget, clean_plan, orchestrator_on
from app.agents.replies import (
    LABEL_NOTE,
    OUT_OF_SCOPE_REPLY,
    PLAN_TRUNCATED_REPLY,
    SCHEDULE_REPLY,
    fallback_reply,
    next_step,
)
from app.agents.understanding import (
    ASK_DESCRIPTION,
    RECENT_TURNS,
    UNCLEAR_DESCRIPTION,
    Ask,
    all_fields_required,
    grounded_focus,
)
from app.config import Settings
from app.diet.checks import diet_failures, guidance_ids, release_diet, web_ids
from app.diet.checks import label_ids as read_label_ids
from app.diet.guidance import diet_footer, diet_list_reply
from app.documents.changes import EDITED_ITEMS_NOTE
from app.enrichment.openfda import LabelText
from app.llm import LLM, LLMError, LLMResponse
from app.memory.session import Recall
from app.qa.abbreviation_answers import abbreviation_question, paper_abbreviations
from app.qa.answer_text import cited_ids, parse_answer, plain_text
from app.qa.care_lead import care_team_lead
from app.qa.excerpts import Evidence, release_answer, release_excerpts, verified_fallback
from app.qa.followups import choose_followups
from app.qa.grounding import CLARIFY_MEDICINE, check_paper_support
from app.qa.history_gap import find_history_gap
from app.qa.label_purpose import answer_purpose, entry_for
from app.qa.label_purposes import (
    LabelFound,
    PlainUses,
    PurposeRow,
    answer_purposes,
    explainer_message,
    plain_uses,
)
from app.qa.medicine_answers import (
    LIST_INTENTS,
    MedicineQuestion,
    answer_medicine_list,
    asked_entries,
    missing_medicines,
    selected_entries,
)
from app.qa.prompts import diet_agent_on, fill_prompt
from app.qa.references import REFERENCE, named_medicines, resolve_reference
from app.qa.sources import GUIDANCE, LABEL, PAPERS, SCHEDULE, WEB, SourceBook
from app.qa.validators import (
    Check,
    Failure,
    ValidationResult,
    preferred_reader_name,
    validate_answer,
)
from app.qa.visit_fallback import visit_fallback
from app.safety.gate import GateResult
from app.safety.messages import TIER1_MESSAGE
from app.safety.rules import Tier
from app.summary.profile import ConfirmedProfile
from app.tools.label_tools import SEARCH_FDA_LABEL
from app.tools.paper_medicines import READ_ORIGINAL_MEDICINE_ENTRIES, MedicineEntries
from app.tools.registry import ToolContext, ToolRegistry
from app.tracing import trace_step, traced_node

logger = logging.getLogger(__name__)

# Only confirmed-paper tools may contribute answer evidence (ADR-0045).
MEDICATION_TOOLS = (
    "get_confirmed_medicines",
    "search_patient_document",
    "read_original_medicine_entries",  # the whole medicine list, for "which are new?" (ADR-0061)
)
# The summary and schedule agents (ADR-0063). Each gets only its own read-only tools.
SUMMARY_TOOLS = ("search_patient_document", "get_confirmed_medicines")
SCHEDULE_TOOLS = (
    "read_original_medicine_entries",
    "search_patient_document",
    "get_schedule",  # context for grouping by time of day; never citable evidence
)
# The diet agent (ADR-0073): the papers, the sourced guidance with this patient's cautions, and a
# medicine's label warnings. It runs only when DIET_AGENT is on.
DIET_TOOLS = (
    "read_diet_guidance",
    "search_patient_document",
    "read_condition_diet",  # official diet advice for the condition the papers name
    "search_fda_label",
)
AGENT_TOOLS = {
    "MEDICINE": MEDICATION_TOOLS,
    "SUMMARY": SUMMARY_TOOLS,
    "SCHEDULE": SCHEDULE_TOOLS,
    "DIET": DIET_TOOLS,
}
# Only for a question read as "what is it for" (ADR-0070): a label's general use, cited as [L#].
PURPOSE_TOOLS = ("read_label_purposes",)
ALL_AGENT_TOOLS = tuple(
    dict.fromkeys(name for names in (*AGENT_TOOLS.values(), PURPOSE_TOOLS) for name in names)
)
MAX_ATTEMPTS = 2  # the first answer, and one retry that tells the model what failed
# Sent back for each tool call past the question's limit (ADR-0069). No new tool will run.
TOOL_LIMIT_NOTE = (
    "Not run: this question has used all of its tool calls. Answer now with what you already "
    "found, and do not ask for more tools."
)
# Routes whose reply code wrote from original text: only model words count towards the merged
# word limit (ADR-0065).
CODE_WRITTEN_ROUTES = frozenset(
    {
        "LABEL_PURPOSE",
        "LABEL_PURPOSES",  # code writes the reply; only checked label phrases come from a model
        "PAPER_LIST",
        "PAPER_EXCERPT",
        "DIET_LIST",  # the code-written diet list, after the diet agent's answer failed
        "CLARIFY",
        "ABBREVIATION_KEY",
    }
)
# Inside a part these run without the parts' shared lock, so the parts' model calls overlap.
MODEL_NODES = frozenset({"agent", "validators"})
RECURSION_LIMIT = 60  # LangGraph's own safety stop; the real limits are in Settings

NO_SOURCES_YET = (
    "(No sources yet. Search the confirmed uploaded papers for passages labeled D1, D2, ... .)"
)


class Route(BaseModel):
    """What the router (a small, fast model) decides. It never answers the patient."""

    model_config = ConfigDict(json_schema_extra=all_fields_required)

    route: Literal["MEDICINE", "SCHEDULE", "SUMMARY", "DIET", "OUT_OF_SCOPE"]
    rewritten_question: str
    focus_medicine: str | None = None
    # The router's reading of the message (ADR-0070); code checks the medicine it names.
    ask: Ask = Field(default="OTHER", description=ASK_DESCRIPTION)
    unclear_medicine: bool = Field(default=False, description=UNCLEAR_DESCRIPTION)


class Citation(BaseModel):
    id: str  # such as "D1"
    kind: Literal["paper", "label", "term", "schedule", "guidance", "web"]
    page: int | None = None
    label: str  # the words the tag shows: "From your papers, page 1"
    url: str | None = None  # an official health page's link (kind "web")


class QuestionResult(BaseModel):
    """Everything the endpoint needs. Only `reply` and `followups` hold patient-facing text."""

    reply: str
    followups: list[str]
    citations: list[Citation]
    outcome: Literal["emergency", "answered", "redirect", "out_of_scope", "fallback", "conflict"]
    tier: int
    decided_by: str
    task: str
    focus_medicine: str | None
    tool_names: list[str]
    failed_checks: list[str]
    attempts: int
    retrieval_mode: str
    fallback_reason: str | None
    gate_ms: int
    total_ms: int
    # A short cleaned reason for the failed model call (class, status, API error type and message).
    # Eval output only: it is never stored in QALog or returned by /ask.
    fallback_detail: str | None = None
    # What the safety gate decided (no patient text). The alert policy reads it (ADR-0060).
    gate: GateResult | None = None
    # Original passages shown under a model-written answer (ADR-0059). Empty in excerpt mode,
    # where the excerpts are the answer itself.
    evidence: list[Evidence] = []


class QuestionState(TypedDict, total=False):
    question: str
    started: float
    gate: GateResult
    gate_ms: int
    tier: Tier
    route: str
    agent_question: str
    focus_medicine: str | None
    # A planned part's medicine, checked by code (ADR-0065). It wins over the earlier conversation.
    planned_focus: str | None
    # The reply is a code-written list or fixed text, so its words are not the model's.
    code_written: bool
    messages: list[dict[str, Any]]
    last_reply: LLMResponse
    tool_names: list[str]
    sources: SourceBook
    attempts: int
    failed_checks: list[str]
    validation: ValidationResult
    stop: str | None  # why the loop ended early: timeout, tool_limit or model_error
    fallback_detail: str | None  # the cleaned reason (LLMError.detail) behind a model_error
    outcome: str
    fallback_reason: str | None
    reply: str
    followups: list[str]
    cited: list[str]
    evidence: list[Evidence]
    historical_gap: bool
    budget: ToolBudget  # the question's tool calls, shared by every part (ADR-0065)
    word_limit: int  # the answer's word limit; a question about several medicines gets more
    plan: list[PlanPart]  # two or three parts from the planner, after code's checks
    preset_route: str | None  # a part's route, chosen by the planner and checked by code
    # The rest of the planner's reading of a part, which the router then checks (ADR-0070).
    preset_ask: Ask
    preset_focus: str | None
    preset_unclear: bool
    original_question: str  # inside a part: the patient's whole question
    # What the message asks, read by the router or the planner and checked by code (ADR-0070).
    ask: Ask
    unclear_medicine: bool
    understood_focus: str | None  # the model's medicine, kept only if code could ground it


@dataclass(frozen=True)
class QuestionDeps:
    """Everything the graph needs from outside, so tests can replace each part."""

    llm: LLM
    settings: Settings
    profile: ConfirmedProfile
    profile_text: str
    answer_template: str
    router_prompt: str
    registry: ToolRegistry  # already narrowed to the agents' tools; each agent gets its own few
    tools: ToolContext  # the patient is fixed here, by the server
    gate: Callable[[str], GateResult]
    recall: Recall
    clock: Callable[[], float] = time.monotonic
    # Used only when settings.specialist_agents is on (ADR-0063).
    summary_template: str = ""
    schedule_template: str = ""
    # Used only when the diet agent is on too (ADR-0073).
    diet_template: str = ""
    # Used only when the orchestrator is on (ADR-0065).
    planner_prompt: str = ""
    # "What is each of my medicines for?" in plain words (ADR-0069); "" turns that reply off.
    label_explainer_prompt: str = ""


def _defang(text: str) -> str:
    """Swap every angle bracket for its fullwidth look-alike, as the safety classifier does.

    Nothing typed by the patient, written by the router, said earlier in the conversation or
    carried in the profile can then open or close a tag, or forge our <app_note>. The fullwidth
    signs read the same to a person and to the model, so "temperature > 101" keeps its meaning.
    """
    return text.replace("<", "＜").replace(">", "＞")


def _router_message(profile: ConfirmedProfile, question: str, recall: Recall) -> str:
    medicines = _defang(
        "\n".join("- " + ", ".join([m.name_as_written, *m.other_names]) for m in profile.medicines)
    )
    recent = "\n".join(
        f"Patient: {turn.question}\nAfterCare: {turn.answer}"
        for turn in recall.turns[-RECENT_TURNS:]
    )
    return (
        f"<medicines>\n{medicines or '(none)'}\n</medicines>\n"
        f"<recent_conversation>\n{_defang(recent) or '(none)'}\n</recent_conversation>\n"
        f"<question>\n{_defang(question)}\n</question>"
    )


def _reading_note(ask: str, focus: str | None, asked: list[str], labels: bool = False) -> str:
    """What the router or planner read the message to ask (ADR-0070), told to the agent so it
    answers the whole of it. Code writes these words; the names come from the confirmed papers."""
    if ask == "LIST":
        return (
            " The app read this message as asking which medicines the patient takes: name "
            "every medicine in their papers' medicine list."
        )
    if ask == "NEW":
        return (
            " The app read this message as asking which of the patient's medicines their papers "
            "mark NEW."
        )
    if ask == "STOPPED":
        return (
            " The app read this message as asking which of the patient's medicines their papers "
            "say to stop, hold or pause. Read the medicine list once, then name each one with "
            "its own line."
        )
    if ask == "PURPOSE":
        what = focus or (", ".join(asked) if asked else "each of the patient's medicines")
        note = f" The app read this message as asking what {what} is for: answer for each one."
        if labels:
            note += (
                " Read the medicine list once, then call read_label_purposes once for every "
                "medicine whose reason the papers do not give."
            )
        return note
    if focus:
        return f" The app worked out that this message is about {focus}."
    return ""


def _first_message(question: str, tier: Tier, reading: str = "") -> str:
    # The note sits in a tag because every angle bracket in the question is swapped out, so the
    # patient cannot type a note of their own that looks like ours.
    return (
        f"{_defang(question)}\n\n"
        "<app_note>App note, not from the patient: the app's safety check rated this message "
        f"TIER {int(tier)}. Your own safety check can only raise that, never lower it."
        f"{_defang(reading)} "
        "Use the search tools to find your sources before you answer.</app_note>"
    )


# Papers write the diagnosis heading many ways, including the abbreviation "Dx".
DIAGNOSIS_QUERY = (
    "why you were in the hospital principal diagnosis diagnoses Dx discharge diagnosis "
    "reason for admission"
)


def _with_diagnosis(message: dict[str, Any], passages: list[dict[str, Any]]) -> dict[str, Any]:
    """The diet agent's first message, with the papers' passages that may state the diagnosis."""
    if not passages:
        return message
    found = "\n".join(
        f"[{p['id']}] (page {p['page']}, {p['section']}): {p['text']}" for p in passages
    )
    note = (
        "<app_note>App note, not from the patient: the app searched the papers for why the "
        "patient was in hospital. Use a passage only if it states the diagnosis or the reason "
        "for the stay, and cite its ID.\n"
        f"{_defang(found)}</app_note>"
    )
    return {**message, "content": f"{message['content']}\n\n{note}"}


def build_question_graph(
    deps: QuestionDeps,
    *,
    part_prefix: str | None = None,
    part_lock: "threading.RLock | None" = None,
):
    """The whole-question graph, or with `part_prefix` the graph for one orchestrator part: it
    starts after the gate and context (they ran once for the whole question) and its route was
    already chosen by the planner and checked by code (ADR-0065)."""
    settings = deps.settings
    registries = {
        route: deps.registry.only(name for name in names if name in deps.registry.names)
        for route, names in AGENT_TOOLS.items()
    }
    purpose_registry = deps.registry.only(
        name for name in (*MEDICATION_TOOLS, *PURPOSE_TOOLS) if name in deps.registry.names
    )
    templates = {
        "MEDICINE": deps.answer_template,
        "SUMMARY": deps.summary_template,
        "SCHEDULE": deps.schedule_template,
        "DIET": deps.diet_template,
    }
    # Without the specialist agents, only the medication agent runs (ADR-0044); the diet agent
    # runs only when it is switched on as well (ADR-0073).
    agent_routes = (
        tuple(r for r in AGENT_TOOLS if r != "DIET" or diet_agent_on(settings))
        if settings.specialist_agents
        else ("MEDICINE",)
    )

    def _agent_route(state: QuestionState) -> str:
        """Which agent is answering. Anything unexpected is the medication agent, as before."""
        route = state.get("route", "MEDICINE")
        return route if route in agent_routes else "MEDICINE"

    def labels_offered(route: str, ask: str | None) -> bool:
        """A question read as "what is it for" also gets the drug label's general use: in model
        mode only (excerpt mode shows paper excerpts alone), with the switch and the service on."""
        return (
            route == "MEDICINE"
            and ask == "PURPOSE"
            and settings.answer_release == "model"
            and settings.label_purposes
            and deps.tools.openfda is not None
        )

    def registry_for(state: QuestionState) -> ToolRegistry:
        """The answering agent's tools."""
        route = _agent_route(state)
        if labels_offered(route, state.get("ask")):
            return purpose_registry
        return registries[route]

    def asked_medicines(state: QuestionState) -> list[str]:
        """The medicines a list or purposes question is about: those it names, else all."""
        named = named_medicines(deps.profile, state["question"])
        return named or [m.name_as_written for m in deps.profile.medicines]

    def word_limit(state: QuestionState) -> int:
        """A question about several medicines gets a short sentence for each (ADR-0070), and a
        diet answer a short list of foods (ADR-0073)."""
        if _agent_route(state) == "DIET":
            return settings.diet_answer_words
        if _agent_route(state) == "SCHEDULE":
            return settings.schedule_answer_words  # a day's medicines, one line per time
        if list_intent(state) is None:
            return settings.max_answer_words
        extra = settings.words_per_listed_medicine * len(asked_medicines(state))
        return settings.max_answer_words + extra

    def db_lock():
        """Parts share one database session; a model step that reads it takes the parts' lock."""
        return part_lock if part_lock is not None else contextlib.nullcontext()

    def safety_gate(state: QuestionState) -> dict[str, Any]:
        begun = deps.clock()
        gate = deps.gate(state["question"])
        return {"gate": gate, "tier": gate.tier, "gate_ms": int((deps.clock() - begun) * 1000)}

    def after_gate(state: QuestionState) -> str:
        if state["tier"] == Tier.EMERGENCY:
            return "emergency"
        # Only an unrecoverable edit history stops Ask; a recorded edit is withheld from the
        # profile and search, and the answer goes on with a fixed note (ADR-0066).
        if deps.profile.review_blocks_answers:
            return "document_changes"
        if abbreviation_question(state["question"]):
            return "paper_term"
        return "load_context"

    def emergency(state: QuestionState) -> dict[str, Any]:
        # The fixed words, with no model and no retrieval (ADR-0030, ADR-0041).
        return {
            "outcome": "emergency",
            "route": "NONE",
            "reply": state["gate"].fixed_reply or TIER1_MESSAGE,
            "followups": [],
            "cited": [],
        }

    def paper_term(state: QuestionState) -> dict[str, Any]:
        term = abbreviation_question(state["question"])
        entries = paper_abbreviations(deps.tools.db, deps.tools.patient_id) if deps.tools.db else []
        entry = next((e for e in entries if e["term"] == term), None)
        sources = SourceBook()
        if entry:
            sources.texts["T1"] = f"{term}: {entry['meaning']}"
            sources.meta["T1"] = {"kind": "term", "label": entry["source"]}
            sources.texts["D3001"] = entry["quote"]
            sources.meta["D3001"] = {"kind": PAPERS, "page": entry["page"]}
            text = (
                f"Abbreviation key: **{term}** means **{entry['meaning']}**. [T1]\n\n"
                f"Your uploaded papers contain “{term}”. [D3001] "
                "This explains the term; it does not say you currently have a symptom."
            )
            cited = ["T1", "D3001"]
            evidence = [Evidence(id="D3001", page=entry["page"], text=entry["quote"])]
        else:
            text = (
                "I could not verify that abbreviation in your current uploaded papers. "
                "Please check your document or ask your care team."
            )
            cited, evidence = [], []
        if state["tier"] == Tier.CARE_TEAM:
            text = f"{care_team_lead(deps.profile)}\n\n{text}"
        return {
            "outcome": "answered",
            "route": "ABBREVIATION_KEY",
            "reply": text,
            "followups": [],
            "cited": cited,
            "sources": sources,
            "evidence": evidence,
        }

    def document_changes(state: QuestionState) -> dict[str, Any]:
        notices = deps.profile.review_notices[:3]
        text = "Changes need checking.\n\n" + "\n\n".join(notices)
        if len(deps.profile.review_notices) > 3:
            text += "\n\nMore changed items are listed on your Summary page."
        text += (
            "\n\nOpen Summary to review the changes. I cannot use edited details as paper facts."
        )
        if state["tier"] == Tier.CARE_TEAM:
            text = f"{care_team_lead(deps.profile)}\n\n{text}"
        return {
            "outcome": "conflict",
            "route": "NONE",
            "reply": text,
            "followups": [],
            "cited": [],
        }

    def load_context(state: QuestionState) -> dict[str, Any]:
        # This fixed check runs after the safety gate, on verified originals only.
        gap = find_history_gap(state["question"], deps.tools)
        if gap is not None:
            sources = SourceBook()
            passages = [gap.history, gap.discharge_list]
            sources.add_tool_result(
                "search_patient_document",
                {
                    "ok": True,
                    "data": {"passages": [p.model_dump() for p in passages]},
                },
            )
            return {
                "historical_gap": True,
                "sources": sources,
                "outcome": "conflict",
                "route": "NONE",
                "reply": gap.answer(deps.profile),
                "followups": [],
                "cited": [p.id for p in passages],
                "evidence": gap.evidence(),
            }
        # Short-term memory was loaded by the endpoint into deps.recall; start a clean run.
        return {
            "messages": [],
            "tool_names": [],
            "sources": SourceBook(),
            "attempts": 0,
            "failed_checks": [],
            "stop": None,
            "budget": ToolBudget(settings.max_tool_calls),
        }

    def part_start(_state: QuestionState) -> dict[str, Any]:
        # The budget, the start time, the tier and the gate come from the whole question.
        return {
            "messages": [],
            "tool_names": [],
            "sources": SourceBook(),
            "attempts": 0,
            "failed_checks": [],
            "stop": None,
        }

    def list_intent(state: QuestionState) -> MedicineQuestion | None:
        """The medicine-list reply a reading asks for, if any: the list, the new ones, or what
        each one is for. One medicine's purpose is not a list (ADR-0070)."""
        if state.get("route") != "MEDICINE" or state.get("understood_focus"):
            return None
        return LIST_INTENTS.get(state.get("ask", "OTHER"))

    def clarify_reference(state: QuestionState) -> dict[str, Any]:
        reply = CLARIFY_MEDICINE
        if state["tier"] == Tier.CARE_TEAM:
            reply = f"{care_team_lead(deps.profile)}\n\n{reply}"
        return {
            "outcome": "answered",
            "route": "CLARIFY",
            "reply": reply,
            "followups": [],
            "cited": [],
        }

    def code_list(
        state: QuestionState, answer: str | None
    ) -> tuple[str, list[str], list[Evidence]] | None:
        """The code-written list for a plain medicine-list question, when the model's own answer
        is missing, blocked or leaves a medicine out (ADR-0061). None means: keep the answer.

        Reads the complete original rows. If the table layout is not recognised there is nothing
        to check against, so the regular checks stand alone, as for any other question.
        """
        intent = list_intent(state)
        if intent is None or deps.tools.db is None:
            return None
        tool = READ_ORIGINAL_MEDICINE_ENTRIES
        try:
            result = ToolRegistry([tool]).run(tool.name, {}, deps.tools)
        except Exception:  # a malformed table must not turn into an error page
            return None
        if not result.get("ok"):
            return None
        entries = asked_entries(
            MedicineEntries.model_validate(result["data"]), deps.profile, state["question"]
        )
        if answer is not None and not missing_medicines(entries, intent, answer):
            return None
        state["sources"].add_tool_result(tool.name, result)
        reply = answer_medicine_list(
            entries, intent, state["tier"], lead=care_team_lead(deps.profile)
        )
        selected = selected_entries(entries, intent)
        return (
            reply,
            [e.id for e in selected],
            [Evidence(id=e.id, page=e.page, text=e.text) for e in selected],
        )

    def medicines_left_out(state: QuestionState, answer: str) -> list[str]:
        """The medicines a list or purposes answer was asked about but never names. Nothing is
        reported when the original rows cannot be read: the other checks still stand."""
        intent = list_intent(state)
        if intent is None or deps.tools.db is None:
            return []
        tool = READ_ORIGINAL_MEDICINE_ENTRIES
        try:
            result = ToolRegistry([tool]).run(tool.name, {}, deps.tools)
        except Exception:  # a malformed table must not turn into an error page
            return []
        if not result.get("ok"):
            return []
        entries = asked_entries(
            MedicineEntries.model_validate(result["data"]), deps.profile, state["question"]
        )
        return missing_medicines(entries, intent, answer)

    def paper_list(state: QuestionState) -> dict[str, Any]:
        tool = READ_ORIGINAL_MEDICINE_ENTRIES
        try:
            result = ToolRegistry([tool]).run(tool.name, {}, deps.tools)
        except Exception:  # a malformed table must fall back to the regular safe workflow
            result = {"ok": False}
        if not result.get("ok"):
            return {"stop": None}
        entries = asked_entries(
            MedicineEntries.model_validate(result["data"]), deps.profile, state["question"]
        )
        sources = state["sources"]
        sources.add_tool_result(tool.name, result)
        intent = list_intent(state) or "list"
        return {
            "outcome": "answered",
            "route": "PAPER_LIST",
            "reply": answer_medicine_list(
                entries, intent, state["tier"], lead=care_team_lead(deps.profile)
            ),
            "followups": [],
            "cited": [e.id for e in selected_entries(entries, intent)],
            "evidence": [
                Evidence(id=e.id, page=e.page, text=e.text)
                for e in selected_entries(entries, intent)
            ],
            "sources": sources,
            "tool_names": [tool.name],
        }

    def label_purpose(state: QuestionState) -> dict[str, Any]:
        """A purpose from the papers if they state one, else the FDA label as general information.

        Plain code writes the whole reply (ADR-0048); the model is not involved.
        """
        medicine = state["understood_focus"]
        sources = state["sources"]
        used: list[str] = []
        entry = None
        try:
            tool = READ_ORIGINAL_MEDICINE_ENTRIES
            result = ToolRegistry([tool]).run(tool.name, {}, deps.tools)
        except Exception:  # a malformed table: the label may still help
            result = {"ok": False}
        if result.get("ok"):
            used.append(READ_ORIGINAL_MEDICINE_ENTRIES.name)
            sources.add_tool_result(READ_ORIGINAL_MEDICINE_ENTRIES.name, result)
            entries = MedicineEntries.model_validate(result["data"]).passages
            entry = entry_for(entries, deps.profile, medicine)

        label = None
        label_id = None
        if entry is None or not entry.purpose_quote:
            try:
                found = ToolRegistry([SEARCH_FDA_LABEL]).run(
                    SEARCH_FDA_LABEL.name, {"medicine": medicine}, deps.tools
                )
            except Exception:  # never let a label problem become an error page
                found = {"ok": False}
            used.append(SEARCH_FDA_LABEL.name)
            if found.get("ok"):
                found = sources.add_tool_result(SEARCH_FDA_LABEL.name, found)
                label = LabelText.model_validate(
                    {k: v for k, v in found["data"].items() if k != "id"}
                )
                label_id = found["data"].get("id")

        reply, cited = answer_purpose(
            medicine, entry, label, label_id, state["tier"], lead=care_team_lead(deps.profile)
        )
        return {
            "outcome": "answered",
            "route": "LABEL_PURPOSE",
            "reply": reply,
            "followups": [],
            "cited": cited,
            "sources": sources,
            "tool_names": used,
            "focus_medicine": medicine,
        }

    def label_purposes(state: QuestionState) -> dict[str, Any]:
        """ "What is each of my medicines for?" (ADR-0069): the papers' reason when they give one,
        else the drug label's purpose in plain words, each phrase checked by code against the
        label; a phrase that fails shows the label's own words. One call reads every medicine
        row. If the rows cannot be read, the regular workflow answers instead."""
        sources = state["sources"]
        tool = READ_ORIGINAL_MEDICINE_ENTRIES
        try:
            result = ToolRegistry([tool]).run(tool.name, {}, deps.tools)
        except Exception:  # a malformed table: the regular workflow still answers
            result = {"ok": False}
        if not result.get("ok"):
            return {}
        sources.add_tool_result(tool.name, result)
        used = [tool.name]
        entries = MedicineEntries.model_validate(result["data"]).passages

        rows: list[PurposeRow] = []
        labels: dict[str, LabelFound] = {}
        lookups_until = deps.clock() + settings.label_lookup_seconds
        wanted = set(named_medicines(deps.profile, state["question"]))
        for medicine in deps.profile.medicines:
            if wanted and medicine.name_as_written not in wanted:
                continue
            name = medicine.name_as_written
            status = str(medicine.status)
            entry = entry_for(entries, deps.profile, name)
            if status in ("STOPPED", "PAUSED"):
                supported = entry is not None and entry.status == status
                rows.append(
                    PurposeRow(
                        name=name,
                        status=status,
                        paper_id=entry.id if supported else None,
                        paper_quote=entry.text if supported else None,
                    )
                )
                continue
            if entry is not None and entry.purpose_quote:
                rows.append(
                    PurposeRow(
                        name=name, status=status, paper_id=entry.id, paper_quote=entry.purpose_quote
                    )
                )
                continue
            label = None
            if deps.clock() >= lookups_until:  # a slow label service never holds the question
                rows.append(PurposeRow(name=name, status=status))
                continue
            try:
                found = ToolRegistry([SEARCH_FDA_LABEL]).run(
                    SEARCH_FDA_LABEL.name, {"medicine": name}, deps.tools
                )
            except Exception:  # never let a label problem become an error page
                found = {"ok": False}
            used.append(SEARCH_FDA_LABEL.name)
            if found.get("ok"):
                found = sources.add_tool_result(SEARCH_FDA_LABEL.name, found)
                text = LabelText.model_validate(
                    {k: v for k, v in found["data"].items() if k != "id"}
                )
                label_id = found["data"].get("id")
                if text.found and text.purpose and label_id:
                    label = LabelFound(source_id=label_id, purpose=text.purpose)
                    labels[label_id] = label
            rows.append(PurposeRow(name=name, status=status, label=label))

        # If one label answered for two medicines, a reworded phrase could land under the wrong
        # one: both then show the label's own words instead.
        shared = Counter(row.label.source_id for row in rows if row.label is not None)
        labels = {key: label for key, label in labels.items() if shared[key] == 1}
        checked: dict[str, str] = {}
        if labels:
            try:
                answer = deps.llm.extract(
                    model=settings.model_fast,
                    system=deps.label_explainer_prompt,
                    user=explainer_message(
                        [
                            (row.label, row.name)
                            for row in rows
                            if row.label is not None and row.label.source_id in labels
                        ]
                    ),
                    schema=PlainUses,
                    max_tokens=settings.label_explainer_max_tokens,
                    thinking=False,
                )
                checked = plain_uses(answer, labels)
            except (LLMError, ValueError):
                checked = {}  # every medicine then shows its label's own words
        rows = [
            PurposeRow(
                name=row.name,
                status=row.status,
                paper_id=row.paper_id,
                paper_quote=row.paper_quote,
                label=row.label,
                plain_use=checked.get(row.label.source_id) if row.label else None,
            )
            for row in rows
        ]
        reply, cited = answer_purposes(rows, state["tier"], lead=care_team_lead(deps.profile))
        return {
            "outcome": "answered",
            "route": "LABEL_PURPOSES",
            "reply": reply,
            "followups": [],
            "cited": cited,
            "evidence": [
                Evidence(id=cid, page=sources.meta[cid]["page"], text=sources.texts[cid])
                for cid in dict.fromkeys(cited)
                if sources.meta[cid]["kind"] == "paper"
            ],
            "sources": sources,
            "tool_names": used,
        }

    def written_by_code(state: QuestionState) -> dict[str, Any] | None:
        """The code-written reply for a list or purpose question, when the agent's own answer
        failed its checks, could not be released or ran out of time (ADR-0070). None means no
        such reply applies. After a timeout no drug label is looked up: there is no time left."""
        if _agent_route(state) == "DIET":
            # The code-written list, with the papers' own limits first (ADR-0073).
            return {
                "outcome": "answered",
                "route": "DIET_LIST",
                "reply": f"{diet_list_reply(deps.profile)}\n\n{diet_footer(deps.profile)}",
                "followups": [],
                "cited": [],
                "evidence": [],
            }
        intent = list_intent(state)
        has_time = state.get("stop") != "timeout"
        lookups = deps.tools.openfda is not None and deps.tools.db is not None and has_time
        if intent == "purposes" and lookups and deps.label_explainer_prompt:
            explained = label_purposes(state)
            if explained:
                return explained
        if intent is not None:
            listed = code_list(state, None)
            if listed is not None:
                return {
                    "outcome": "answered",
                    "route": "PAPER_LIST",
                    "reply": listed[0],
                    "followups": [],
                    "cited": listed[1],
                    "evidence": listed[2],
                }
            return None
        if state.get("ask") == "PURPOSE" and state.get("understood_focus") and lookups:
            return label_purpose(state)
        return None

    def after_paper_list(state: QuestionState) -> str:
        return END if state.get("outcome") == "answered" else "agent"

    def planner(state: QuestionState) -> dict[str, Any]:
        """Ask the planner. Two or three parts go to the `parts` node. A one-part plan keeps
        today's path with the planner's route (a lone OUT_OF_SCOPE still asks the router); an
        error or a plan code rejects keeps today's path exactly, router included (ADR-0065)."""
        question, _ = resolve_reference(deps.profile, state["question"], deps.recall)
        try:
            plan = deps.llm.extract(
                model=settings.model_fast,
                system=deps.planner_prompt,
                user=_router_message(deps.profile, question, deps.recall),
                schema=Plan,
                max_tokens=settings.planner_max_tokens,
            )
        except LLMError:
            return {}
        cleaned = clean_plan(
            plan,
            profile=deps.profile,
            question=question,
            tier=state["tier"],
            max_parts=settings.max_plan_parts,
        )
        if cleaned is None:
            return {}
        checks = [*state["failed_checks"], *(["PLAN_TRUNCATED"] if cleaned.truncated else [])]
        if len(cleaned.parts) == 1:
            only = cleaned.parts[0]
            if only.route == "OUT_OF_SCOPE":
                # A refusal is never final on one model's reading: the router decides it too.
                return {"failed_checks": checks}
            return {
                "preset_route": only.route,
                "preset_ask": only.ask,
                "preset_focus": only.focus_medicine,
                "preset_unclear": only.unclear_medicine,
                "failed_checks": checks,
            }
        return {"route": "MULTI", "plan": cleaned.parts, "failed_checks": checks}

    def after_load(state: QuestionState) -> str:
        if state.get("historical_gap"):
            return END
        if state.get("preset_route"):
            return "router"  # the app chose the route for its own fixed question
        if orchestrator_on(settings) and state["tier"] != Tier.CARE_TEAM:
            return "planner"
        return "router"

    def after_planner(state: QuestionState) -> str:
        return "parts" if state.get("route") == "MULTI" else "router"

    def router(state: QuestionState) -> dict[str, Any]:
        """Read what the message asks (ADR-0070): the router model, or the planner's reading of
        this part. Code then checks the medicine it names before anything uses it."""
        question = state["question"]
        decision: Route | None = None
        if state.get("preset_route"):
            # The planner chose and code checked the route (ADR-0065), and read the part.
            decision = Route(
                route=state["preset_route"],
                rewritten_question=question,
                focus_medicine=state.get("preset_focus") or state.get("planned_focus"),
                ask=state.get("preset_ask", "OTHER"),
                unclear_medicine=state.get("preset_unclear", False),
            )
        if decision is None:
            try:
                decision = deps.llm.extract(
                    model=settings.model_fast,
                    system=deps.router_prompt,
                    user=_router_message(deps.profile, question, deps.recall),
                    schema=Route,
                    max_tokens=settings.router_max_tokens,
                )
            except LLMError:
                # Unsure goes to the medication agent, which has its own scope rule (rule 6);
                # with no reading, only a medicine the message names is its focus.
                named = named_medicines(deps.profile, question)
                decision = Route(
                    route="MEDICINE",
                    rewritten_question=question,
                    focus_medicine=named[0] if len(named) == 1 else None,
                )

        route = decision.route
        if decision.ask == "STOPPED" and route == "SUMMARY":
            # Preserve the model's explicit medicine-status reading instead of discarding it
            # as OTHER below. No question keywords or treatment decision are inferred here.
            route = "MEDICINE"
        if route == "SUMMARY" and not settings.specialist_agents:
            route = "MEDICINE"  # the medication agent answered these before ADR-0063
        if route == "DIET" and "DIET" not in agent_routes:
            route = "MEDICINE"  # without the diet agent, the medication agent answers (ADR-0073)
        if state["tier"] == Tier.CARE_TEAM:
            route = "MEDICINE"  # a symptom always gets the care-team answer

        focus, guessed = grounded_focus(
            deps.profile,
            decision.focus_medicine,
            question,
            deps.recall,
            whole_message=state.get("original_question"),
        )
        # The model reads, but may not add facts or remove symptoms in a rewrite: the agent gets
        # the patient's own words, with only "it" filled in by the checked medicine.
        rewritten = question
        if focus and not named_medicines(deps.profile, question):
            rewritten = REFERENCE.sub(lambda _match: focus, question)
        update: dict[str, Any] = {
            "route": route,
            "agent_question": rewritten,
            "focus_medicine": focus,
            # Which list or purpose reply applies only to a medicine question (ADR-0070).
            "ask": decision.ask if route == "MEDICINE" else "OTHER",
            "understood_focus": focus,
            # A medicine the model chose that the message and the conversation never mention
            # is a guess: the patient is asked which one they mean instead.
            "unclear_medicine": decision.unclear_medicine or guessed,
        }
        if route in agent_routes:
            ask = update["ask"]
            named = named_medicines(deps.profile, question)
            labels = labels_offered(route if route in agent_routes else "MEDICINE", ask)
            reading = "" if update["unclear_medicine"] else _reading_note(ask, focus, named, labels)
            first = _first_message(rewritten, state["tier"], reading)
            update["messages"] = [{"role": "user", "content": first}]
        return update

    def after_router(state: QuestionState) -> str:
        if state["unclear_medicine"]:
            return "clarify_reference"
        if list_intent(state) == "stopped" and deps.tools.db is not None:
            # An explicit stop/hold-list intent needs the papers' own conditions, not a
            # generated draft. Missing evidence still goes through the normal safe path.
            return "paper_list"
        if (
            settings.answer_release == "excerpts"
            and state["route"] == "MEDICINE"
            and deps.tools.db is not None
        ):
            # Excerpt mode shows only code-written text and the papers' own words (ADR-0046). In
            # model mode the agent answers these too, and these replies are its fallback.
            focus = state["understood_focus"]
            if state["ask"] == "PURPOSE" and focus and deps.tools.openfda is not None:
                return "label_purpose"  # the papers, else the label's own words (ADR-0048)
            if list_intent(state):
                return "paper_list"
        if state["route"] in agent_routes:
            return "agent"
        return {"SCHEDULE": "schedule_reply", "OUT_OF_SCOPE": "out_of_scope_reply"}.get(
            state["route"], "agent"
        )

    def schedule_reply(_state: QuestionState) -> dict[str, Any]:
        return {"outcome": "redirect", "reply": SCHEDULE_REPLY, "followups": [], "cited": []}

    def out_of_scope_reply(_state: QuestionState) -> dict[str, Any]:
        return {
            "outcome": "out_of_scope",
            "reply": OUT_OF_SCOPE_REPLY,
            "followups": [],
            "cited": [],
        }

    def agent(state: QuestionState) -> dict[str, Any]:
        if deps.clock() - state["started"] > settings.agent_timeout_seconds:
            return {"stop": "timeout"}
        update: dict[str, Any] = {}
        if _agent_route(state) in ("DIET", "SUMMARY") and len(state["messages"]) == 1:
            # The diet agent's advice depends on the diagnosis (ADR-0079), and the summary agent
            # explains it; their own searches often missed a heading such as "Dx", so code looks
            # it up once before the first turn.
            update["messages"] = [_with_diagnosis(state["messages"][0], _diagnosis_passages(state))]
        system = fill_prompt(
            templates[_agent_route(state)],
            patient_profile=_defang(deps.profile_text),
            retrieved_sources=NO_SOURCES_YET,
            user_question=_defang(state["agent_question"]),
        )
        try:
            reply = deps.llm.complete(
                model=settings.model_main,
                system=system,
                messages=update.get("messages", state["messages"]),
                tools=registry_for(state).specs(),
                max_tokens=settings.answer_max_tokens,
            )
        except LLMError as error:
            return {"stop": "model_error", "fallback_detail": error.detail, **update}
        return {"last_reply": reply, **update}

    def _diagnosis_passages(state: QuestionState) -> list[dict[str, Any]]:
        # The agent step runs unlocked so parts can call the model at once; this search uses
        # the database, so it takes the parts' lock like every other tool step.
        with db_lock():
            result = state["sources"].add_tool_result(
                "search_patient_document",
                run_tool(state, "search_patient_document", {"query": DIAGNOSIS_QUERY}),
            )
        return result.get("data", {}).get("passages", []) if result.get("ok") else []

    def after_agent(state: QuestionState) -> str:
        if state.get("stop"):
            return "fallback"
        return "tools" if state["last_reply"].tool_calls else "validators"

    def run_tool(state: QuestionState, name: str, raw_input: dict[str, Any]) -> dict[str, Any]:
        try:
            registry = registry_for(state)
            # Only a tool this agent really has is named: the model chose the name, and a made-up
            # one could carry patient words into the trace (ADR-0031).
            known = name if name in registry.names else "unknown"
            with trace_step(f"tool:{known}") as record:
                result = registry.run(name, raw_input, deps.tools)
                if not result.get("ok"):
                    record.status = "error"
                    record.error_category = "tool_error"
                return result
        except Exception as error:  # noqa: BLE001  (a broken tool must not end the conversation)
            logger.error("tool %s failed: %s", name, type(error).__name__)
            return {"ok": False, "error": "That tool did not work. Answer without it."}

    def tools(state: QuestionState) -> dict[str, Any]:
        reply = state["last_reply"]
        names = list(state["tool_names"])
        budget = state.get("budget")
        wanted = len(reply.tool_calls)
        granted = (
            budget.take_up_to(wanted)
            if budget is not None
            else max(0, min(wanted, settings.max_tool_calls - len(names)))
        )
        if granted == 0:
            # Nothing left at all: the limit still ends the loop in the safe fallback.
            with trace_step("tool_limit") as record:
                record.status = "fallback"
            return {"stop": "tool_limit"}
        if granted < wanted:
            # One request that goes over the limit runs up to it; the model is told the rest
            # were skipped and answers with what it has, so the work already done is not lost.
            with trace_step("tool_limit_partial") as record:
                record.status = "skipped"
        sources = state["sources"]
        results: list[dict[str, Any]] = []
        for call in reply.tool_calls[granted:]:
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": call.id,
                    "content": json.dumps({"ok": False, "error": TOOL_LIMIT_NOTE}),
                    "is_error": True,
                }
            )
        for call in reply.tool_calls[:granted]:
            names.append(call.name)
            outcome = sources.add_tool_result(call.name, run_tool(state, call.name, call.input))
            block: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": call.id,
                "content": json.dumps(outcome),
            }
            if not outcome.get("ok"):
                block["is_error"] = True
            results.append(block)
        # The API wants the results in the order the calls were made.
        order = {call.id: index for index, call in enumerate(reply.tool_calls)}
        results.sort(key=lambda block: order[block["tool_use_id"]])
        messages = [
            *state["messages"],
            {"role": "assistant", "content": reply.content},
            {"role": "user", "content": results},
        ]
        return {"messages": messages, "tool_names": names}

    def after_tools(state: QuestionState) -> str:
        return "fallback" if state.get("stop") else "agent"

    def validators(state: QuestionState) -> dict[str, Any]:
        raw = state["last_reply"].text
        sources = state["sources"]
        tier = state["tier"]
        if plain_text(parse_answer(raw).visible) == TIER1_MESSAGE:
            tier = Tier.EMERGENCY  # the model's own safety check found one the gate missed
        limit = word_limit(state)
        result = validate_answer(
            raw,
            tier=tier,
            profile=deps.profile,
            retrieved=sources.texts,
            settings=settings,
            evidence=sources.evidence,
            reader_name=preferred_reader_name(state.get("original_question") or state["question"]),
            # Only an answer about several medicines, or a diet list (ADR-0073), gets the larger
            # limit and the lighter reading-level scoring of repeated names (ADR-0070); an answer
            # about one medicine keeps both.
            max_words=(
                limit if list_intent(state) or _agent_route(state) in ("DIET", "SCHEDULE") else None
            ),
            # A summary quotes the papers' own medical words ("osteoarthritis"); those are not
            # vocabulary the agent can simplify, so they do not count toward the reading level.
            papers_words=(
                " ".join(
                    sources.texts[cid]
                    for cid in cited_ids(parse_answer(raw).visible)
                    if sources.meta.get(cid, {}).get("kind") == PAPERS and cid in sources.texts
                )
                if _agent_route(state) == "SUMMARY"
                else None
            ),
        )
        if result.passed and tier != Tier.EMERGENCY and _agent_route(state) == "DIET":
            # The diet agent decides what to suggest; code checks its cautions (ADR-0073).
            problems = diet_failures(parse_answer(raw).visible, sources)
            if problems:
                result = ValidationResult(
                    failures=[Failure(check=Check.DIET_CAUTION, detail=" ".join(problems))]
                )
        if result.passed and tier != Tier.EMERGENCY and list_intent(state):
            # A list or purposes answer must name every medicine it asks about (ADR-0061,
            # ADR-0070); a gap goes back to the model once with the names, not to the patient.
            with db_lock():
                missing = medicines_left_out(state, plain_text(parse_answer(raw).visible))
            if missing:
                result = ValidationResult(
                    failures=[
                        Failure(
                            check=Check.INCOMPLETE_LIST,
                            detail="Your answer leaves out medicines the question asks about: "
                            f"{', '.join(missing)}. Give one short sentence for each, with its "
                            "citation.",
                        )
                    ]
                )
        if result.passed and tier != Tier.EMERGENCY:
            if deps.clock() - state["started"] > settings.agent_timeout_seconds:
                return {
                    "validation": ValidationResult(
                        failures=[
                            Failure(
                                check=Check.UNSUPPORTED_CLAIM,
                                detail="The time limit was reached before paper support "
                                "could be checked.",
                            )
                        ]
                    ),
                    "stop": "timeout",
                    "attempts": state["attempts"] + 1,
                    "failed_checks": [*state["failed_checks"], Check.UNSUPPORTED_CLAIM.value],
                }
            diet = _agent_route(state) == "DIET"
            labels = (
                read_label_ids(sources) if state.get("ask") == "PURPOSE" or diet else frozenset()
            )
            result = check_paper_support(
                raw,
                profile=deps.profile,
                retrieved=sources.texts,
                llm=deps.llm,
                settings=settings,
                searched_papers=sources.paper_search_completed,
                label_ids=labels,
                schedule_ids=frozenset(
                    cid for cid, meta in sources.meta.items() if meta["kind"] == SCHEDULE
                ),
                # Official pages are judged by the model like guidance; only the code-written
                # guidance and cautions are checked by code alone.
                guidance_ids=(guidance_ids(sources) | web_ids(sources)) if diet else frozenset(),
                # Lines backed only by the guidance and cautions were checked by code just above
                # (diet_failures); lines citing the papers or a label still go to the model.
                code_checked_ids=guidance_ids(sources) if diet else frozenset(),
            )
        return {
            "validation": result,
            "attempts": state["attempts"] + 1,
            "failed_checks": [*state["failed_checks"], *result.checks],
            "word_limit": limit,
        }

    def after_validators(state: QuestionState) -> str:
        if state.get("stop") == "timeout":
            return "fallback"
        if state["validation"].passed:
            return "finalize"
        return "retry" if state["attempts"] < MAX_ATTEMPTS else "fallback"

    def retry(state: QuestionState) -> dict[str, Any]:
        messages = [
            *state["messages"],
            {"role": "assistant", "content": state["last_reply"].content},
            {"role": "user", "content": state["validation"].retry_reason()},
        ]
        return {"messages": messages}

    def fallback(state: QuestionState) -> dict[str, Any]:
        # A list or purpose question still gets its code-written reply from the original rows
        # and the drug label (ADR-0061, ADR-0048, ADR-0069, ADR-0070).
        model_mode = settings.answer_release == "model" or _agent_route(state) == "DIET"
        coded = written_by_code(state) if model_mode else None
        if coded is not None:
            return coded
        # Exact original text is a useful safe response when generated wording fails.
        # No rejected claim is shown, and emergency/limit handling still comes first.
        quoted = None
        read_originals = getattr(deps.tools.search, "verified_passages", None)
        if not state.get("stop") and deps.tools.db is not None and read_originals is not None:
            # Recheck current ownership/version/original text rather than trusting a stale
            # tool result's flag. Only passages already retrieved for this question qualify.
            selected = [
                passage
                for passage in read_originals(deps.tools.patient_id)
                if passage.id in state["sources"].texts
                and passage.text == state["sources"].texts[passage.id]
            ]
            fresh = SourceBook()
            fresh.add_tool_result(
                "search_patient_document",
                {"ok": True, "data": {"passages": [p.model_dump() for p in selected]}},
            )
            with db_lock():
                quoted = visit_fallback(
                    deps.tools.db,
                    deps.tools.patient_id,
                    deps.profile,
                    state["question"],
                    fresh,
                    state["tier"],
                    state.get("ask", "OTHER"),
                    focus=state.get("understood_focus"),
                )
            quoted = quoted or verified_fallback(
                question=state["question"],
                sources=fresh,
                profile=deps.profile,
                tier=state["tier"],
                ask=state.get("ask", "OTHER"),
                focus=state.get("understood_focus"),
                route=state.get("route"),
            )
        if quoted is not None:
            return {
                "outcome": "answered",
                "route": "PAPER_EXCERPT",
                "reply": quoted.text,
                "followups": [],
                "cited": quoted.cited,
                "evidence": quoted.evidence,
                "fallback_reason": "verified_excerpt",
            }
        return {
            "outcome": "fallback",
            "fallback_reason": state.get("stop") or "validators",
            "fallback_detail": state.get("fallback_detail"),
            "reply": fallback_reply(deps.profile, state["tier"]),
            "followups": [],
            "cited": [],
        }

    def finalize_diet(state: QuestionState) -> dict[str, Any]:
        """The diet agent's answer after its last gate, or the code-written list (ADR-0073).
        Excerpt mode shows no model wording (ADR-0046), so it gets the list as well."""
        released = (
            release_diet(state["last_reply"].text, state["sources"])
            if settings.answer_release == "model"
            else None
        )
        if released is None or released.blocked:
            coded = written_by_code(state)
            blocked = [Check.UNSUPPORTED_CLAIM.value] if released is not None else []
            return {
                **coded,
                "code_written": True,
                "failed_checks": [*state["failed_checks"], *blocked],
            }
        official = bool(set(released.cited) & web_ids(state["sources"]))
        return {
            "outcome": "answered",
            "reply": f"{released.text}\n\n{diet_footer(deps.profile, official_pages=official)}",
            "code_written": False,
            "followups": choose_followups(
                state["question"], tier=state["tier"], focus_medicine=state.get("focus_medicine")
            ),
            "cited": released.cited,
            "evidence": released.evidence,
            "failed_checks": state["failed_checks"],
        }

    def finalize(state: QuestionState) -> dict[str, Any]:
        parsed = parse_answer(state["last_reply"].text)  # the hidden <analysis> is dropped here
        known = state["sources"].texts
        cited = [cid for cid in dict.fromkeys(cited_ids(parsed.visible)) if cid in known]
        said_911 = plain_text(parsed.visible) == TIER1_MESSAGE
        if not said_911 and _agent_route(state) == "DIET":
            return finalize_diet(state)
        release = release_answer if settings.answer_release == "model" else release_excerpts
        excerpt = (
            release(
                state["last_reply"].text,
                question=state["agent_question"],
                sources=state["sources"],
                profile=deps.profile,
                tier=state["tier"],
                ask=state.get("ask", "OTHER"),
                focus=state.get("understood_focus"),
            )
            if not said_911
            else None
        )
        listed = None
        if excerpt is not None and excerpt.blocked and settings.answer_release == "model":
            # The checks passed but the last gate held the answer back: a list or purpose question
            # still gets its code-written reply instead of "could not verify" (ADR-0070).
            coded = written_by_code(state)
            if coded is not None:
                return {
                    "followups": [],
                    **coded,
                    "code_written": True,
                    "failed_checks": [*state["failed_checks"], Check.UNSUPPORTED_CLAIM.value],
                }
        if excerpt is not None and settings.answer_release == "model":
            # A list question: keep the model's wording only if it names every medicine.
            listed = code_list(state, None if excerpt.blocked else plain_text(parsed.visible))
        incomplete = listed is not None and not excerpt.blocked
        reply = TIER1_MESSAGE if said_911 else (listed[0] if listed else excerpt.text)
        if not said_911 and _agent_route(state) == "SCHEDULE":
            # The reminder times are the patient's own choices, not the papers' words, so code
            # points to them instead of the model stating them (ADR-0063).
            reply = f"{reply}\n\n{SCHEDULE_REPLY}"
        shown = cited if said_911 else (listed[1] if listed else excerpt.cited)
        if not said_911 and any(
            state["sources"].meta.get(cid, {}).get("kind") == LABEL for cid in shown
        ):
            # A label's general use is never the patient's own reason: code says so, every time.
            reply = f"{reply}\n\n{LABEL_NOTE}"
        step = None if said_911 else next_step(plain_text(reply), state.get("understood_focus"))
        if step:
            reply = f"{reply}\n\n{step}"
        return {
            "outcome": "emergency" if said_911 else "answered",
            # The model's own safety check found an emergency the gate missed: report it as one.
            **({"tier": Tier.EMERGENCY} if said_911 else {}),
            "reply": reply,
            "code_written": not said_911 and bool(listed or excerpt.blocked),
            "followups": []
            if said_911 or listed or excerpt.blocked
            else choose_followups(
                state["question"], tier=state["tier"], focus_medicine=state.get("focus_medicine")
            ),
            "cited": shown,
            "evidence": [] if said_911 else (listed[2] if listed else excerpt.evidence),
            "failed_checks": [
                *state["failed_checks"],
                *([Check.UNSUPPORTED_CLAIM.value] if excerpt and excerpt.blocked else []),
                *(["INCOMPLETE_LIST"] if incomplete else []),
            ],
        }

    def run_part(state: QuestionState, number: int, part: PlanPart, lock: "threading.Lock"):
        """One part through the same code paths and specialist loop as a whole question."""
        graph = build_question_graph(deps, part_prefix=f"part{number}:", part_lock=lock)
        try:
            final = graph.invoke(
                {
                    "question": part.question,
                    "original_question": state["question"],
                    "preset_route": part.route,
                    "preset_ask": part.ask,
                    "preset_unclear": part.unclear_medicine,
                    "planned_focus": part.focus_medicine,
                    "started": state["started"],
                    "gate": state["gate"],
                    "tier": state["tier"],
                    "budget": state["budget"],
                },
                {"recursion_limit": RECURSION_LIMIT},
            )
        except Exception as error:  # noqa: BLE001  (one failed part must not hide the others)
            logger.error("question part failed: %s at %s", type(error).__name__, _where(error))
            failed = PartResult(
                route=part.route,
                outcome="fallback",
                reply=fallback_reply(deps.profile, state["tier"]),
                cited=[],
                evidence=[],
                failed_checks=[],
                tool_names=[],
                focus_medicine=None,
            )
            return failed, SourceBook()
        route = final.get("route") or part.route
        result = PartResult(
            route=route,
            outcome=final["outcome"],
            reply=final["reply"],
            cited=final.get("cited", []),
            evidence=final.get("evidence", []),
            failed_checks=final.get("failed_checks", []),
            tool_names=final.get("tool_names", []),
            focus_medicine=final.get("focus_medicine"),
            model_written=route not in CODE_WRITTEN_ROUTES and not final.get("code_written"),
            max_words=final.get("word_limit"),
        )
        return result, final.get("sources") or SourceBook()

    def parts(state: QuestionState) -> dict[str, Any]:
        """Run the planner's parts at the same time, then let code join their checked answers.

        Model calls overlap; every other step holds one lock, because the parts share the
        request's database session (ADR-0065)."""
        # Re-entrant: a locked step (such as the fallback) may take it again for its own database
        # read; a plain Lock would wait on itself forever and hang the whole question.
        lock = threading.RLock()
        planned = state["plan"]
        with ThreadPoolExecutor(max_workers=len(planned)) as pool:
            futures = [
                # Each part gets its own copy of the request context, so its trace steps and
                # model usage still belong to this request.
                pool.submit(contextvars.copy_context().run, run_part, state, number, part, lock)
                for number, part in enumerate(planned, 1)
            ]
            done = [future.result() for future in futures]
        merged = merge_parts(
            [result for result, _ in done],
            profile=deps.profile,
            tier=state["tier"],
            max_words=settings.max_answer_words,
        )
        sources = SourceBook()
        for _, book in done:
            sources.texts.update(book.texts)
            sources.meta.update(book.meta)
            sources.evidence.extend(book.evidence)
        return {
            "outcome": merged.outcome,
            "route": "MULTI:" + "+".join(result.route for result, _ in done),
            "reply": merged.reply,
            "followups": choose_followups(
                state["question"], tier=state["tier"], focus_medicine=merged.focus_medicine
            )
            if merged.outcome == "answered"
            else [],
            "cited": merged.cited,
            "evidence": merged.evidence,
            "sources": sources,
            "failed_checks": [*state["failed_checks"], *merged.failed_checks],
            "tool_names": merged.tool_names,
            "focus_medicine": merged.focus_medicine,
        }

    def locked(node: Callable[[QuestionState], dict[str, Any]]):
        def run(state: QuestionState) -> dict[str, Any]:
            with part_lock:
                return node(state)

        return run

    graph = StateGraph(QuestionState)
    whole_only = (
        ("safety_gate", safety_gate),
        ("emergency", emergency),
        ("document_changes", document_changes),
        ("paper_term", paper_term),
        ("load_context", load_context),
        ("planner", planner),
        ("parts", parts),
    )
    for name, node in (
        *(whole_only if part_prefix is None else (("part_start", part_start),)),
        ("paper_list", paper_list),
        ("label_purpose", label_purpose),
        ("clarify_reference", clarify_reference),
        ("router", router),
        ("schedule_reply", schedule_reply),
        ("out_of_scope_reply", out_of_scope_reply),
        ("agent", agent),
        ("tools", tools),
        ("validators", validators),
        ("retry", retry),
        ("fallback", fallback),
        ("finalize", finalize),
    ):
        if part_lock is not None and name not in MODEL_NODES:
            node = locked(node)
        graph.add_node(name, traced_node(name, node, prefix=part_prefix or ""))

    if part_prefix is None:
        graph.add_edge(START, "safety_gate")
        graph.add_conditional_edges(
            "safety_gate",
            after_gate,
            {
                "emergency": "emergency",
                "document_changes": "document_changes",
                "paper_term": "paper_term",
                "load_context": "load_context",
            },
        )
        graph.add_edge("emergency", END)
        graph.add_edge("document_changes", END)
        graph.add_edge("paper_term", END)
        graph.add_edge("parts", END)
        graph.add_conditional_edges(
            "planner", after_planner, {"parts": "parts", "router": "router"}
        )
        graph.add_conditional_edges(
            "load_context", after_load, {END: END, "planner": "planner", "router": "router"}
        )
    else:
        graph.add_edge(START, "part_start")
        graph.add_edge("part_start", "router")
    graph.add_edge("clarify_reference", END)
    graph.add_edge("label_purpose", END)
    # Rows that cannot be read hand the question to the agent; the router already wrote its
    # first message.
    graph.add_conditional_edges("paper_list", after_paper_list, {END: END, "agent": "agent"})
    graph.add_conditional_edges(
        "router",
        after_router,
        {
            "clarify_reference": "clarify_reference",
            "label_purpose": "label_purpose",
            "paper_list": "paper_list",
            "agent": "agent",
            "schedule_reply": "schedule_reply",
            "out_of_scope_reply": "out_of_scope_reply",
        },
    )
    graph.add_edge("schedule_reply", END)
    graph.add_edge("out_of_scope_reply", END)
    graph.add_conditional_edges(
        "agent", after_agent, {"tools": "tools", "validators": "validators", "fallback": "fallback"}
    )
    graph.add_conditional_edges("tools", after_tools, {"agent": "agent", "fallback": "fallback"})
    graph.add_conditional_edges(
        "validators",
        after_validators,
        {"finalize": "finalize", "retry": "retry", "fallback": "fallback"},
    )
    graph.add_edge("retry", "agent")
    graph.add_edge("finalize", END)
    graph.add_edge("fallback", END)
    return graph.compile()


def _where(error: BaseException) -> str:
    """Where an error happened, without its message: messages can echo patient text."""
    frames = traceback.extract_tb(error.__traceback__)
    if not frames:
        return "unknown"
    last = frames[-1]
    return f"{last.filename.rsplit('/', 1)[-1]}:{last.lineno} in {last.name}"


def _citations(sources: SourceBook, cited: list[str]) -> list[Citation]:
    found: list[Citation] = []
    for cid in cited:
        meta = sources.meta.get(cid)
        if meta is None:
            continue
        if meta["kind"] == PAPERS:
            label = f"From your papers, page {meta['page']}"
            found.append(Citation(id=cid, kind="paper", page=meta["page"], label=label))
        elif meta["kind"] == "term":
            found.append(Citation(id=cid, kind="term", label=meta["label"]))
        elif meta["kind"] == SCHEDULE:
            # The patient's own schedule, never styled as their papers (ADR-0076).
            found.append(Citation(id=cid, kind="schedule", label="From your schedule"))
        elif meta["kind"] == WEB:
            # An official health page for the patient's condition, with its link.
            found.append(Citation(id=cid, kind="web", label=meta["title"], url=meta["url"]))
        elif meta["kind"] == GUIDANCE:
            # General guidance, never styled as the patient's own papers (ADR-0073).
            label = (
                "Diet caution"
                if meta.get("caution")
                else f"General guidance: {meta['source'].split(',')[0].split(' (')[0]}"
            )
            found.append(Citation(id=cid, kind="guidance", label=label))
        else:
            found.append(Citation(id=cid, kind="label", label="From the drug label"))
    return found


def _retrieval_mode(deps: QuestionDeps) -> str:
    return str(getattr(deps.tools.search, "last_mode", ""))


def _result(deps: QuestionDeps, state: QuestionState, started: float) -> QuestionResult:
    gate = state.get("gate")
    sources = state.get("sources") or SourceBook()
    reply = state["reply"]
    final = state["outcome"] not in ("emergency", "conflict")
    if final and "PLAN_TRUNCATED" in state.get("failed_checks", []):
        reply = f"{reply}\n\n{PLAN_TRUNCATED_REPLY}"
    if deps.profile.review_notices and final:
        # After the validators and the merge, so it never counts toward the word limit and the
        # Tier 2 care-team line still comes first. The 911 words are never changed.
        reply = f"{reply}\n\n{EDITED_ITEMS_NOTE}"
    return QuestionResult(
        reply=reply,
        followups=state.get("followups", []),
        citations=_citations(sources, state.get("cited", [])),
        outcome=state["outcome"],
        tier=int(state["tier"]),
        decided_by=gate.decided_by if gate else "",
        task=state.get("route", "NONE"),
        focus_medicine=state.get("focus_medicine"),
        tool_names=state.get("tool_names", []),
        failed_checks=state.get("failed_checks", []),
        gate=gate,
        evidence=state.get("evidence", []),
        attempts=state.get("attempts", 0),
        retrieval_mode=_retrieval_mode(deps),
        fallback_reason=state.get("fallback_reason"),
        fallback_detail=state.get("fallback_detail"),
        gate_ms=state.get("gate_ms", 0),
        total_ms=int((deps.clock() - started) * 1000),
    )


def run_question(
    deps: QuestionDeps, question: str, preset_route: str | None = None
) -> QuestionResult:
    """Run the question graph once. Any unexpected error ends in the safe fallback message.

    `preset_route` is for a fixed question the app itself sends, such as the Recommendations
    page's dietary choices (ADR-0073): it skips the planner and the router's model, never the
    gate, the checks or the Tier 2 rule (a symptom still goes to the medication agent)."""
    graph = build_question_graph(deps)
    started = deps.clock()
    initial: dict[str, Any] = {"question": question, "started": started}
    if preset_route is not None:
        initial["preset_route"] = preset_route
    try:
        state = graph.invoke(initial, {"recursion_limit": RECURSION_LIMIT})
    except Exception as error:  # noqa: BLE001  (safety path: any failure means the safe fallback)
        # The type and the place only: an exception's message can hold patient text (ADR-0031).
        logger.error("question graph failed: %s at %s", type(error).__name__, _where(error))
        state = {
            "outcome": "fallback",
            "fallback_reason": "error",
            "reply": fallback_reply(deps.profile, Tier.CARE_TEAM),
            "tier": Tier.CARE_TEAM,
        }
    return _result(deps, state, started)
