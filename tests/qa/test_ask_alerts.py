"""An aide is told, behind the scenes, when the patient may need help (ADR-0060).

The patient's own reply never waits for the email and never changes because of it.
"""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agents.question_graph import Route
from app.config import Settings, get_settings
from app.documents.deps import get_job_runner
from app.llm import LLMUnavailable
from app.models import User
from app.safety.messages import TIER1_MESSAGE
from tests.auth.helpers import FakeProvider, sign_in
from tests.fakes import FakeLLM
from tests.qa.test_ask_api import ask, pretend_outside, reply  # noqa: F401  (fixture applies here)

EMERGENCY = "my chest hurts really badly"
ORDINARY = "What dose of furosemide is listed?"


@pytest.fixture
def outbox(app: FastAPI, settings: Settings, tmp_path: Path) -> Path:
    folder = tmp_path / "outbox"
    changed = settings.model_copy(update={"alerts_outbox_dir": folder})
    app.dependency_overrides[get_settings] = lambda: changed
    return folder


@pytest.fixture
def aide(
    client: TestClient,
    new_client,
    provider: FakeProvider,
    confirmed_patient: str,
    db: Session,
):
    """An accepted aide of the confirmed patient. Returns a function that sets their alerts."""
    invite = client.post(
        f"/patients/{confirmed_patient}/invites", json={"email": "aide@example.com"}
    )
    person = new_client()
    sign_in(person, provider, sub="aide-sub", email="aide@example.com", name="Alan Aide")
    assert person.post(f"/invites/{invite.json()['id']}/accept").status_code == 200
    aide_user = db.exec(select(User).where(User.google_sub == "aide-sub")).one()

    def choose(*, tier1: bool = False, tier2: bool = False) -> None:
        response = client.put(
            f"/patients/{confirmed_patient}/access/{aide_user.id}/alerts",
            json={"tier1": tier1, "tier2": tier2},
        )
        assert response.status_code == 200

    return choose


def messages(folder: Path) -> list[str]:
    return (
        [f.read_text(encoding="utf-8") for f in sorted(folder.glob("*.txt"))]
        if folder.exists()
        else []
    )


# --- an emergency ---


def test_an_emergency_tells_an_aide_who_chose_it_and_the_patient_gets_the_usual_911_words(
    client: TestClient, confirmed_patient: str, aide, outbox: Path
):
    aide(tier1=True)

    body = ask(client, confirmed_patient, EMERGENCY).json()

    assert (body["outcome"], body["answer"]) == ("emergency", TIER1_MESSAGE)
    (message,) = messages(outbox)
    assert "To: aide@example.com" in message and "may need help right now" in message
    assert "chest" not in message.lower()  # no health details, ever


def test_an_aide_who_did_not_choose_alerts_is_not_told(
    client: TestClient, confirmed_patient: str, aide, outbox: Path
):
    body = ask(client, confirmed_patient, EMERGENCY).json()

    assert body["outcome"] == "emergency"
    assert messages(outbox) == []


def test_a_second_emergency_within_the_cooldown_sends_no_second_email(
    client: TestClient, confirmed_patient: str, aide, outbox: Path
):
    aide(tier1=True)

    ask(client, confirmed_patient, EMERGENCY)
    ask(client, confirmed_patient, "I think I am having a heart attack")

    assert len(messages(outbox)) == 1


def test_a_broken_mailer_changes_nothing_the_patient_sees(
    client: TestClient, confirmed_patient: str, aide, monkeypatch: pytest.MonkeyPatch
):
    aide(tier1=True)

    class Broken:
        def send(self, *_args) -> None:
            raise ConnectionError("mail server is down")

    monkeypatch.setattr("app.qa.routes.get_mailer", lambda _settings: Broken())

    response = ask(client, confirmed_patient, EMERGENCY)

    assert response.status_code == 200
    assert response.json()["answer"] == TIER1_MESSAGE


def test_a_full_job_queue_skips_the_alert_and_the_patient_is_still_answered(
    app: FastAPI, client: TestClient, confirmed_patient: str, aide, outbox: Path
):
    aide(tier1=True)

    class Full:
        def has_room(self) -> bool:
            return False

        def submit(self, work) -> None:
            raise AssertionError("nothing should be queued when there is no room")

    app.dependency_overrides[get_job_runner] = lambda: Full()

    response = ask(client, confirmed_patient, EMERGENCY)

    assert response.json()["answer"] == TIER1_MESSAGE
    assert messages(outbox) == []


def test_a_possible_emergency_alerts_even_before_the_papers_are_confirmed(
    app: FastAPI,
    client: TestClient,
    provider: FakeProvider,
    new_client,
    outbox: Path,
    db: Session,
):
    # A fresh patient with an aide and no confirmed papers: the keyword rules still answer with 911
    # and the aide is still told.
    fresh = new_client()
    sign_in(fresh, provider, sub="fresh", email="fresh@example.com", name="Fran Fresh")
    patient_id = fresh.get("/me").json()["patients"][0]["id"]
    invite = fresh.post(f"/patients/{patient_id}/invites", json={"email": "helper@example.com"})
    helper = new_client()
    sign_in(helper, provider, sub="helper-sub", email="helper@example.com", name="Hal Helper")
    helper.post(f"/invites/{invite.json()['id']}/accept")
    helper_user = db.exec(select(User).where(User.google_sub == "helper-sub")).one()
    fresh.put(
        f"/patients/{patient_id}/access/{helper_user.id}/alerts",
        json={"tier1": True, "tier2": False},
    )

    body = ask(fresh, patient_id, EMERGENCY).json()

    assert body["answer"] == TIER1_MESSAGE
    (message,) = messages(outbox)
    assert "Fran Fresh" in message and "To: helper@example.com" in message


# --- care team (Tier 2) ---


def script_tier_2(llm: FakeLLM, *, classifier_fails: bool) -> None:
    """Three safety runs, then a router and an agent that is unavailable (the safe fallback)."""
    for _ in range(3):
        llm.queue_reply(LLMUnavailable("down") if classifier_fails else reply("TIER 2"))
    llm.queue_extraction(Route(route="MEDICINE", rewritten_question=ORDINARY, focus_medicine=None))
    llm.queue_reply(LLMUnavailable("down"))


def test_a_care_team_question_tells_an_aide_who_chose_those_alerts(
    client: TestClient, confirmed_patient: str, aide, outbox: Path, llm: FakeLLM
):
    aide(tier1=True, tier2=True)
    script_tier_2(llm, classifier_fails=False)

    body = ask(client, confirmed_patient, ORDINARY).json()

    assert body["tier"] == 2
    (message,) = messages(outbox)
    assert "care team" in message and "right now" not in message


def test_a_care_team_question_does_not_tell_an_aide_who_chose_emergencies_only(
    client: TestClient, confirmed_patient: str, aide, outbox: Path, llm: FakeLLM
):
    aide(tier1=True, tier2=False)
    script_tier_2(llm, classifier_fails=False)

    assert ask(client, confirmed_patient, ORDINARY).json()["tier"] == 2
    assert messages(outbox) == []


def test_a_safety_check_that_failed_is_never_a_reason_to_email_anyone(
    client: TestClient, confirmed_patient: str, aide, outbox: Path, llm: FakeLLM
):
    aide(tier1=True, tier2=True)
    script_tier_2(llm, classifier_fails=True)

    body = ask(client, confirmed_patient, ORDINARY).json()

    assert body["tier"] == 2  # the gate still takes the safer tier for the patient
    assert messages(outbox) == []  # but nobody is emailed because our own check broke


def test_an_ordinary_question_tells_nobody(
    client: TestClient, confirmed_patient: str, aide, outbox: Path, llm: FakeLLM
):
    aide(tier1=True, tier2=True)
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    llm.queue_extraction(Route(route="MEDICINE", rewritten_question=ORDINARY, focus_medicine=None))
    llm.queue_reply(LLMUnavailable("down"))

    assert ask(client, confirmed_patient, ORDINARY).json()["tier"] == 3
    assert messages(outbox) == []
