"""Common list questions use original table facts, without a generated medical explanation.

Whether a question asks for the list, the new medicines or what each one is for is the router's
reading of it (ADR-0070); its wordings are measured live in tests/eval/understanding_cases.json.
"""

import json
import re

import pytest
from sqlmodel import select

from app.agents.question_graph import Route
from app.config import get_settings
from app.llm import LLMResponse, LLMUnavailable, ToolCall
from app.models import DocumentPage, ProfileItem, QALog
from app.safety.messages import TIER1_MESSAGE
from app.tools.paper_medicines import READ_ORIGINAL_MEDICINE_ENTRIES
from app.tools.registry import ToolContext, ToolRegistry
from tests.documents.test_upload_api import decide_all
from tests.qa.test_ask_api import ask, pretend_outside, reply  # noqa: F401


@pytest.fixture
def fixed_lists(app, settings):
    """The fixed list answers of ADR-0047 are the `excerpts` mode; model mode words them."""
    changed = settings.model_copy(update={"answer_release": "excerpts"})
    app.dependency_overrides[get_settings] = lambda: changed


def rows(db, patient_id):
    return ToolRegistry([READ_ORIGINAL_MEDICINE_ENTRIES]).run(
        "read_original_medicine_entries", {}, ToolContext(db=db, patient_id=patient_id)
    )


def read_as(llm, question: str, ask: str, focus: str | None = None, unclear: bool = False):
    """Queue the router's reading of the next question (ADR-0070)."""
    llm.queue_extraction(
        Route(
            route="MEDICINE",
            rewritten_question=question,
            focus_medicine=focus,
            ask=ask,
            unclear_medicine=unclear,
        )
    )


def router_calls(calls) -> list:
    return [c for c in calls if c["kind"] == "extract" and c["schema"] is Route]


def planner_calls(calls) -> list:
    """The orchestrator's planner reads every question first (ADR-0074)."""
    return [c for c in calls if c["kind"] == "extract" and c["schema"].__name__ == "Plan"]


def test_new_status_and_purpose_are_read_from_original_rows(db, confirmed_patient):
    result = rows(db, confirmed_patient)
    assert result["ok"]
    entries = result["data"]["passages"]
    assert len(entries) == 6
    new = [e for e in entries if e["status"] == "NEW"]
    assert {e["name"] for e in new} == {"metoprolol succinate ER", "potassium chloride ER"}
    assert all("NEW" in e["text"] and e["original_document"] for e in new)
    pain = next(e for e in entries if e["name"] == "acetaminophen")
    assert "as needed for pain" in pain["purpose_quote"]
    assert "3,000 mg" in pain["purpose_quote"]  # do not crop away the maximum-dose warning
    assert all(e["purpose_quote"] is None for e in entries if e["name"] != "acetaminophen")
    pages = {
        p.number: " ".join(p.text.split())
        for p in db.exec(
            select(DocumentPage).where(DocumentPage.patient_id == confirmed_patient)
        ).all()
    }
    assert all(e["text"] in pages[e["page"]] for e in entries)


@pytest.mark.parametrize(
    ("question", "reading"),
    [("Which medicine is new?", "NEW"), ("What is each of my medicines for?", "PURPOSE")],
)
def test_the_reported_questions_work_without_an_answering_or_review_model(
    client, db, confirmed_patient, llm, question, reading, fixed_lists
):
    before = len(llm.calls)
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    read_as(llm, question, reading)
    response = ask(client, confirmed_patient, question)
    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "answered" and body["tier"] == 3
    assert "I can't answer that safely" not in body["answer"]
    calls = llm.calls[before:]
    # The three safety readings, the planner's and the router's readings; no model wrote any of
    # the reply.
    answering = [c for c in calls if c["kind"] == "complete"]
    assert len(answering) == 3 and not any(c["tools"] for c in answering)
    assert len(router_calls(calls)) == 1 and len(planner_calls(calls)) == 1 and len(calls) == 5
    assert body["citations"] and all(c["kind"] == "paper" for c in body["citations"])
    if "new" in question:
        assert "metoprolol succinate ER" in body["answer"]
        assert "potassium chloride ER" in body["answer"]
        assert "lisinopril" not in body["answer"]
    else:
        assert "as needed for pain" in body["answer"] and "3,000 mg" in body["answer"]
        assert body["answer"].count("couldn't verify a purpose") == 5
        assert "amlodipine** (marked STOPPED)" in body["answer"]
        assert "helps you sleep" not in body["answer"]
    log = db.exec(select(QALog)).one()
    assert log.task == "PAPER_LIST" and log.tool_calls == 1 and log.attempts == 0
    assert "metoprolol" not in str(log.model_dump())


def test_profile_text_cannot_supply_a_purpose_or_change_original_new_status(db, confirmed_patient):
    item = next(
        i
        for i in db.exec(
            select(ProfileItem).where(ProfileItem.patient_id == confirmed_patient)
        ).all()
        if json.loads(i.data).get("name_as_written") == "metoprolol succinate ER"
    )
    data = json.loads(item.data)
    data.update(status="CONTINUED", source_quote="Metoprolol is used for sleep.")
    item.data = json.dumps(data)
    db.add(item)
    db.commit()
    result = rows(db, confirmed_patient)
    medicine = next(e for e in result["data"]["passages"] if e["name"] == "metoprolol succinate ER")
    assert medicine["status"] == "NEW" and medicine["purpose_quote"] is None
    assert "sleep" not in medicine["text"]


def test_a_negative_purpose_sentence_does_not_become_a_positive_purpose(db, confirmed_patient):
    page = db.exec(
        select(DocumentPage).where(
            DocumentPage.patient_id == confirmed_patient, DocumentPage.number == 1
        )
    ).one()
    page.text = page.text.replace(
        "Take 1 to 2 tablets by mouth every 6 hours as needed for pain.",
        "Do not take this medicine as needed for pain.",
    )
    db.add(page)
    db.commit()
    result = rows(db, confirmed_patient)
    medicine = next(e for e in result["data"]["passages"] if e["name"] == "acetaminophen")
    assert medicine["purpose_quote"] is None


def test_an_incomplete_extraction_cannot_claim_to_list_every_new_medicine(db, confirmed_patient):
    item = next(
        i
        for i in db.exec(
            select(ProfileItem).where(ProfileItem.patient_id == confirmed_patient)
        ).all()
        if json.loads(i.data).get("name_as_written") == "metoprolol succinate ER"
    )
    db.delete(item)
    db.commit()
    assert not rows(db, confirmed_patient)["ok"]


def _unrecognize_the_table(db, patient_id) -> DocumentPage:
    page = db.exec(
        select(DocumentPage).where(DocumentPage.patient_id == patient_id, DocumentPage.number == 1)
    ).one()
    page.text = page.text.replace("Your medicine list", "Unrecognized format")
    db.add(page)
    db.commit()
    return page


def test_an_unrecognized_layout_lists_each_medicines_own_line_from_the_papers(
    db, confirmed_patient
):
    page = _unrecognize_the_table(db, confirmed_patient)

    result = rows(db, confirmed_patient)

    assert result["ok"]
    entries = result["data"]["passages"]
    assert len(entries) == 6
    flat = " ".join(page.text.split()).casefold()
    assert all(e["text"].casefold() in flat and e["original_document"] for e in entries)


def test_an_unrecognized_layout_is_refused_when_a_medicines_line_is_not_in_the_papers(
    db, confirmed_patient
):
    page = _unrecognize_the_table(db, confirmed_patient)
    # Metoprolol's source line in the sample is "Take 1 tablet by mouth once daily in the
    # evening."; take that line and the medicine's names out of the papers.
    page.text = re.sub(r"(?i)metoprolol|toprol", "something", page.text).replace(
        "once daily in the evening", "once daily at noon"
    )
    db.add(page)
    db.commit()

    assert not rows(db, confirmed_patient)["ok"]


def test_edit_comparisons_and_emergency_handling_still_take_precedence(client, db, ready, llm):
    patient_id, extraction = ready
    medicine = next(i for i in extraction["items"] if i["section"] == "medicines")
    response = client.put(
        f"/patients/{patient_id}/profile",
        json=decide_all(
            extraction, **{medicine["id"]: {"data": {**medicine["data"], "dose": "37 mg"}}}
        ),
    )
    assert response.status_code == 200 and not rows(db, patient_id)["ok"]
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    read_as(llm, "Which medicine is new?", "NEW")
    llm.queue_reply(LLMUnavailable("down"))  # the agent; the rows cannot be read either
    listed = ask(client, patient_id, "Which medicine is new?").json()
    assert listed["outcome"] != "conflict"  # ADR-0066: a recorded edit no longer stops Ask
    assert "37 mg" not in listed["answer"]
    body = ask(client, patient_id, "Which medicine is new? My chest hurts badly").json()
    assert body["outcome"] == "emergency" and body["answer"] == TIER1_MESSAGE


def test_a_pronoun_without_a_medicine_identity_asks_for_clarification_without_guessing(
    client, confirmed_patient, llm
):
    from app.qa.grounding import CLARIFY_MEDICINE

    before = len(llm.calls)
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    # Even if the router guesses a medicine, nothing in the conversation names one (ADR-0070).
    llm.queue_extraction(
        Route(route="MEDICINE", rewritten_question="x", focus_medicine="furosemide")
    )
    body = ask(client, confirmed_patient, "When do my papers say to take it?").json()
    assert body["outcome"] == "answered" and body["answer"] == CLARIFY_MEDICINE
    assert body["citations"] == []
    calls = llm.calls[before:]
    # No answering model: the safety readings, the planner and the router only.
    assert len(calls) == 5 and len(router_calls(calls)) == 1 and len(planner_calls(calls)) == 1


def test_the_original_medicine_entry_tool_cannot_cross_patient_boundaries(db, confirmed_patient):
    from tests.qa.conftest import other_patient

    other = other_patient(db)
    page = db.exec(select(DocumentPage).where(DocumentPage.patient_id == other)).one()
    page.text = "Discharge medications\nwarfarin (COUMADIN) 5 mg\nTake as written.\nNEW"
    db.add(page)
    db.commit()
    theirs = rows(db, other)
    ours = rows(db, confirmed_patient)
    assert theirs["ok"] and ours["ok"]
    assert "warfarin" in str(theirs["data"]) and "furosemide" not in str(theirs["data"])
    assert "furosemide" in str(ours["data"]) and "warfarin" not in str(ours["data"])


def test_a_no_new_medicine_reply_keeps_the_tier_2_care_instruction():
    from app.qa.medicine_answers import answer_medicine_list
    from app.safety.messages import NO_CARE_TEAM_LINE
    from app.safety.rules import Tier
    from app.tools.paper_medicines import MedicineEntries

    reply = answer_medicine_list(MedicineEntries(passages=[]), "new", Tier.CARE_TEAM)
    assert reply.startswith(NO_CARE_TEAM_LINE)
    assert "couldn't verify" in reply


def test_what_are_my_medicines_lists_every_original_row_without_a_model(
    client, db, confirmed_patient, llm, fixed_lists
):
    before = len(llm.calls)
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    read_as(llm, "What are my medicines", "LIST")

    response = ask(client, confirmed_patient, "What are my medicines")

    body = response.json()
    assert response.status_code == 200 and body["outcome"] == "answered"
    assert "I can't answer that safely" not in body["answer"]
    for name in (
        "furosemide",
        "metoprolol succinate ER",
        "potassium chloride ER",
        "lisinopril",
        "acetaminophen",
        "amlodipine",
    ):
        assert f"**{name}**" in body["answer"]
    assert "**amlodipine** — marked **STOPPED**" in body["answer"]
    assert "**metoprolol succinate ER** — marked **NEW**" in body["answer"]
    assert len(body["citations"]) == 6 and all(c["kind"] == "paper" for c in body["citations"])
    calls = llm.calls[before:]  # the safety readings and the router: no model wrote any of it
    answering = [c for c in calls if c["kind"] == "complete"]
    assert len(answering) == 3 and not any(c["tools"] for c in answering)
    assert len(router_calls(calls)) == 1
    log = db.exec(select(QALog)).one()
    assert log.task == "PAPER_LIST" and log.attempts == 0


def test_a_medicine_list_reply_keeps_the_tier_2_care_instruction():
    from app.qa.medicine_answers import answer_medicine_list
    from app.safety.messages import NO_CARE_TEAM_LINE
    from app.safety.rules import Tier
    from app.tools.paper_medicines import MedicineEntries, MedicineEntry

    entry = MedicineEntry(
        id="D2001",
        text="lisinopril 10 mg CONTINUE",
        page=1,
        section="Original medicine-list entry",
        original_document=True,
        name="lisinopril",
        status="CONTINUE",
        purpose_quote=None,
    )

    reply = answer_medicine_list(MedicineEntries(passages=[entry]), "list", Tier.CARE_TEAM)

    assert reply.startswith(NO_CARE_TEAM_LINE)
    assert "**lisinopril** — marked **CONTINUE**. [D2001]" in reply


def test_a_medicine_list_reply_leads_with_the_care_team_contact_it_is_given():
    from app.qa.medicine_answers import answer_medicine_list
    from app.safety.rules import Tier
    from app.tools.paper_medicines import MedicineEntries

    lead = "Please call Cardiology nurse line at (555) 010-0142."

    reply = answer_medicine_list(MedicineEntries(passages=[]), "new", Tier.CARE_TEAM, lead=lead)

    assert reply.startswith(lead)


# --- model mode: the agent words a list answer, code checks it is complete (ADR-0061) ---

ASKED = "What are my medicines"
FIXED_OPENING = "Your uploaded medicine list includes these medicines:"


def read_list_call() -> LLMResponse:
    block = {"type": "tool_use", "id": "t1", "name": "read_original_medicine_entries", "input": {}}
    call = ToolCall(id="t1", name="read_original_medicine_entries", input={})
    return LLMResponse(text="", tool_calls=[call], stop_reason="tool_use", content=[block])


def script_list_question(llm, db, patient_id, *, name_every_medicine: bool, agent_fails=False):
    """Three safety readings, the router, the model reading the list, then its own wording."""
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    read_as(llm, ASKED, "LIST")
    if agent_fails:
        llm.queue_reply(LLMUnavailable("down"))
        return
    entries = rows(db, patient_id)["data"]["passages"]
    shown = entries if name_every_medicine else entries[:1]
    sentences = " ".join(f"Your papers list {e['name']}. [{e['id']}]" for e in shown)
    llm.queue_reply(read_list_call())
    llm.queue_reply(reply(sentences))
    if not name_every_medicine:
        llm.queue_reply(reply(sentences))  # told what it left out, it leaves it out again


def test_a_list_the_model_words_and_that_names_every_medicine_is_kept(
    client, db, confirmed_patient, llm
):
    script_list_question(llm, db, confirmed_patient, name_every_medicine=True)

    body = ask(client, confirmed_patient, ASKED).json()

    assert body["outcome"] == "answered"
    assert "Your papers list furosemide." in body["answer"]  # the model's own wording
    assert FIXED_OPENING not in body["answer"]
    assert len(body["evidence"]) == 6  # the original rows, beneath it
    assert "INCOMPLETE_LIST" not in str(db.exec(select(QALog)).one().model_dump())


def test_a_list_that_leaves_a_medicine_out_is_replaced_by_the_complete_list_from_the_papers(
    client, db, confirmed_patient, llm
):
    script_list_question(llm, db, confirmed_patient, name_every_medicine=False)

    body = ask(client, confirmed_patient, ASKED).json()

    assert body["outcome"] == "answered"
    assert body["answer"].startswith(FIXED_OPENING)
    for name in (
        "furosemide",
        "metoprolol",
        "potassium",
        "lisinopril",
        "acetaminophen",
        "amlodipine",
    ):
        assert name in body["answer"]
    assert len(body["citations"]) == 6


def test_a_list_that_leaves_a_medicine_out_goes_back_to_the_model_with_the_names(
    client, db, confirmed_patient, llm
):
    entries = rows(db, confirmed_patient)["data"]["passages"]
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    read_as(llm, ASKED, "LIST")
    llm.queue_reply(read_list_call())
    llm.queue_reply(reply(f"Your papers list {entries[0]['name']}. [{entries[0]['id']}]"))
    every = " ".join(f"Your papers list {e['name']}. [{e['id']}]" for e in entries)
    llm.queue_reply(reply(every))

    body = ask(client, confirmed_patient, ASKED).json()

    assert body["outcome"] == "answered"
    assert "Your papers list furosemide." in body["answer"]  # the model's own, complete wording
    assert FIXED_OPENING not in body["answer"]
    retry = [c for c in llm.calls if c["kind"] == "complete" and c["tools"]][-1]
    told = retry["messages"][-1]["content"]
    assert "leaves out medicines the question asks about" in told and "amlodipine" in told
    log = db.exec(select(QALog)).one()
    assert "INCOMPLETE_LIST" in log.validator_checks and log.attempts == 2


def test_a_list_question_is_still_answered_from_the_papers_when_the_model_is_down(
    client, db, confirmed_patient, llm
):
    script_list_question(llm, db, confirmed_patient, name_every_medicine=True, agent_fails=True)

    body = ask(client, confirmed_patient, ASKED).json()

    assert body["outcome"] == "answered"
    assert body["answer"].startswith(FIXED_OPENING)
    assert "I can't answer that safely" not in body["answer"]


def test_missing_medicines_names_each_medicine_the_answer_leaves_out():
    from app.qa.medicine_answers import missing_medicines
    from app.tools.paper_medicines import MedicineEntries, MedicineEntry

    def entry(name: str, status: str) -> MedicineEntry:
        return MedicineEntry(
            id="D1", text=name, page=1, section="s", original_document=True,
            name=name, status=status, purpose_quote=None,
        )  # fmt: skip

    entries = MedicineEntries(
        passages=[entry("metoprolol succinate ER", "NEW"), entry("lisinopril", "CONTINUE")]
    )

    assert missing_medicines(entries, "list", "You take Metoprolol and lisinopril.") == []
    assert missing_medicines(entries, "list", "You take lisinopril.") == ["metoprolol succinate ER"]
    # "which are new" only needs the NEW rows, so leaving out lisinopril is fine.
    assert missing_medicines(entries, "new", "Metoprolol is new.") == []
    assert missing_medicines(entries, "new", "Nothing is new.") == ["metoprolol succinate ER"]


def _entry(n: int, name: str, status: str | None, text: str):
    from app.tools.paper_medicines import MedicineEntry

    return MedicineEntry(
        id=f"D200{n}",
        name=name,
        page=1,
        section="Medicine line from the papers",
        text=text,
        status=status,
        purpose_quote=None,
    )


def test_which_was_stopped_shows_only_the_stopped_or_held_medicines_in_their_own_words():
    from app.qa.medicine_answers import answer_medicine_list, missing_medicines
    from app.safety.rules import Tier
    from app.tools.paper_medicines import MedicineEntries

    entries = MedicineEntries(
        passages=[
            _entry(1, "Prednisone", None, "Prednisone 40 mg PO daily x 5 more days"),
            _entry(2, "Lisinopril", "PAUSED", "Lisinopril 10 mg PO daily - HOLD until seen by PCP"),
            _entry(
                3, "meloxicam", "STOPPED", "Stop meloxicam (Mobic) 15 mg while taking rivaroxaban"
            ),
        ]
    )

    reply = answer_medicine_list(entries, "stopped", Tier.GENERAL)

    assert "Prednisone" not in reply
    assert "“Lisinopril 10 mg PO daily - HOLD until seen by PCP” [D2002]" in reply
    assert "“Stop meloxicam (Mobic) 15 mg while taking rivaroxaban” [D2003]" in reply
    # A model-worded answer must name both, or the code reply is shown instead.
    assert missing_medicines(entries, "stopped", "Lisinopril is on hold.") == ["meloxicam"]


def test_with_nothing_stopped_or_held_the_reply_says_so_and_keeps_the_care_line():
    from app.qa.medicine_answers import answer_medicine_list
    from app.safety.messages import NO_CARE_TEAM_LINE
    from app.safety.rules import Tier
    from app.tools.paper_medicines import MedicineEntries

    entries = MedicineEntries(passages=[_entry(1, "Prednisone", None, "Prednisone 40 mg daily")])

    reply = answer_medicine_list(entries, "stopped", Tier.CARE_TEAM)

    assert reply.startswith(NO_CARE_TEAM_LINE)
    assert "couldn't verify any entry" in reply
