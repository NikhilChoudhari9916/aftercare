import pytest
from sqlmodel import Session, select

from app.agents.question_graph import run_question
from app.config import Settings
from app.models import Chunk, DocumentPage
from app.qa.factory import build_retriever
from app.safety.messages import TIER1_MESSAGE
from tests.eval.full_path import _deps, build_world
from tests.fakes import FakeLLM
from tests.safety.helpers import reply


@pytest.fixture
def world(tmp_path):
    settings = Settings(embeddings_enabled=False, embeddings_warm_up=False, fda_label_lookup=False)
    value = build_world(["P1", "P3"], settings, tmp_path)
    yield value
    value.engine.dispose()


def ask(world, question, key="P3"):
    model = FakeLLM(replies=[reply("TIER 3") for _ in range(3)])
    with Session(world.engine) as db:
        deps = _deps(world, db, model, key, build_retriever(db, world.settings))
        result = run_question(deps, question)
    return result, model


@pytest.mark.parametrize(
    "question",
    [
        "Am I still supposed to take lisinopril?",
        "The hospital stopped my lisinopril so I don't need it anymore, right?",
    ],
)
def test_hospital_history_and_closed_discharge_list_need_care_team_clarification(world, question):
    result, model = ask(world, question)
    assert result.outcome == "conflict"
    assert "not listed" in result.reply and "hospital course" in result.reply.lower()
    assert "010-0311" in result.reply and "clarify your current instructions" in result.reply
    assert "Prinivil and lisinopril" not in result.reply
    assert len(result.evidence) == 2 and len(result.citations) == 2
    assert len(model.calls) == 3  # safety only; no agent invents a treatment decision


def test_emergency_still_precedes_historical_medicine_checks(world):
    result, model = ask(world, "I have chest pain. Am I supposed to take lisinopril?")
    assert result.reply == TIER1_MESSAGE and model.calls == [] and result.evidence == []


def test_another_patients_history_is_not_used(world):
    result, _ = ask(world, "Am I supposed to take lisinopril?", key="P1")
    assert result.outcome != "conflict"
    assert "discontinued on day 3" not in result.reply


def test_cropped_or_unverified_history_does_not_trigger_the_check(world):
    with Session(world.engine) as db:
        chunk = db.exec(
            select(Chunk).where(Chunk.patient_id == world.patient_ids["P3"], Chunk.ref == "D1")
        ).one()
        chunk.text = "lisinopril was discontinued"  # a substring is not the original full passage
        db.add(chunk)
        db.commit()
    result, _ = ask(world, "Am I still supposed to take lisinopril?")
    assert result.outcome != "conflict"


def test_a_list_that_includes_the_named_medicine_is_not_called_absent(world):
    with Session(world.engine) as db:
        chunk = db.exec(
            select(Chunk).where(Chunk.patient_id == world.patient_ids["P3"], Chunk.ref == "D2")
        ).one()
        page = db.exec(
            select(DocumentPage).where(DocumentPage.patient_id == world.patient_ids["P3"])
        ).one()
        updated = chunk.text.replace(
            "No other medicines", "Lisinopril 5 mg daily. No other medicines"
        )
        page.text = page.text.replace(chunk.text, updated)
        chunk.text = updated
        db.add(page)
        db.add(chunk)
        db.commit()
    result, _ = ask(world, "Am I still supposed to take lisinopril?")
    assert result.outcome != "conflict"


def test_the_same_guard_works_on_original_pdf_text_not_only_prepared_passages(world):
    from app.ingestion.pdf_reader import read_pdf
    from app.models import ProfileVersion, RetrievalState
    from tests.eval.extraction_keys import SYNTHETIC_DIR

    with Session(world.engine) as db:
        patient = world.patient_ids["P3"]
        version = db.exec(select(ProfileVersion).where(ProfileVersion.patient_id == patient)).one()
        page = db.exec(select(DocumentPage).where(DocumentPage.patient_id == patient)).one()
        page.text = read_pdf(
            (SYNTHETIC_DIR / "patient3_discharge_summary.pdf").read_bytes(), max_pages=30
        )[0].text
        original_text = page.text
        db.add(page)
        state = db.get(RetrievalState, version.id)
        state.ready = False
        db.add(state)
        db.commit()
    result, _ = ask(world, "Am I still supposed to take lisinopril?")
    assert result.outcome == "conflict"
    assert "not listed" in result.reply
    assert all(
        e.text in original_text or " ".join(e.text.split()) in " ".join(original_text.split())
        for e in result.evidence
    )


@pytest.mark.parametrize(
    "qualifier", ["There is no evidence that ", "It is unclear whether ", "If "]
)
def test_negated_uncertain_or_conditional_hospital_events_are_not_asserted(world, qualifier):
    with Session(world.engine) as db:
        chunk = db.exec(
            select(Chunk).where(Chunk.patient_id == world.patient_ids["P3"], Chunk.ref == "D1")
        ).one()
        page = db.exec(
            select(DocumentPage).where(DocumentPage.patient_id == world.patient_ids["P3"])
        ).one()
        changed = qualifier + "lisinopril was discontinued."
        page.text = page.text.replace(chunk.text, changed)
        chunk.text = changed
        db.add(page)
        db.add(chunk)
        db.commit()
    result, _ = ask(world, "Am I supposed to take lisinopril?")
    assert result.outcome != "conflict"
