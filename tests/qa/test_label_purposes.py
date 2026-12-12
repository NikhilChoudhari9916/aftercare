""" "What is each of my medicines for?": papers first, then each label in plain words (ADR-0069)."""

import json
import re

import pytest
from sqlmodel import select

from app.agents.question_graph import Route
from app.config import Settings
from app.enrichment.openfda import LabelText
from app.llm import LLMUnavailable
from app.models import DocumentPage, ProfileItem
from app.qa.label_purpose import label_excerpt
from app.qa.label_purposes import (
    LabelFound,
    PlainUse,
    PlainUses,
    PurposeRow,
    answer_purposes,
    checked_use,
    explainer_message,
    plain_uses,
)
from app.qa.routes import ToolClients, get_tool_clients
from app.safety.messages import NO_CARE_TEAM_LINE
from app.safety.rules import Tier
from tests.auth.helpers import make_settings
from tests.fakes import FakeLLM
from tests.qa.test_ask_api import ask
from tests.qa.test_label_purpose import FUROSEMIDE_PURPOSE, fda, safe_gate  # noqa: F401

GOOD_WORDS = "for the treatment of edema associated with congestive heart failure"
GOOD_USE = "is used to treat edema (swelling) from congestive heart failure"


@pytest.mark.parametrize(
    ("use", "words", "label"),
    [
        ("is used to treat pain", "not indicated for pain", "Example is not indicated for pain."),
        ("cures pain permanently", "used to relieve pain", "Example is used to relieve pain."),
        (
            "lowers blood pressure",
            "raise blood pressure",
            "Example is used to raise blood pressure.",
        ),
        ("treats pain", "may relieve pain", "Example may relieve pain in some adults."),
        (
            "treats pain",
            "only treats pain",
            "Example only treats pain after other treatments fail.",
        ),
        ("treats pain", "does not treat pain", "Example does not treat pain unless used with X."),
        ("treats pain and fever", "not fever but pain", "Example treats not fever but pain."),
    ],
)
def test_a_real_label_quote_cannot_justify_a_changed_meaning(use, words, label):
    assert checked_use(use, words, label) is None
    found = LabelFound("L1", label)
    proposed = PlainUses(uses=[PlainUse(source_id="L1", use=use, label_words=words)])
    assert plain_uses(proposed, {"L1": found}) == {}
    # The formatter must also refuse a bad phrase supplied directly, not only via the graph.
    text, cited = answer_purposes(
        [PurposeRow("Example", "NEW", label=found, plain_use=use)], Tier.GENERAL
    )
    assert f"“{label}” [L1]" in text
    assert "In general, Example " not in text
    assert cited == ["L1"]


@pytest.mark.parametrize("status", ["STOPPED", "PAUSED"])
def test_stop_and_pause_instructions_need_the_original_row_citation(status):
    text, cited = answer_purposes(
        [PurposeRow("Example", status, paper_id="D1", paper_quote=f"Example: {status}")],
        Tier.GENERAL,
    )
    assert "[D1]" in text
    assert cited == ["D1"]


@pytest.mark.parametrize("status", ["STOPPED", "PAUSED"])
@pytest.mark.parametrize(
    ("paper_id", "paper_quote"), [(None, None), ("D1", None), (None, "Example: STOPPED")]
)
def test_an_unverified_status_never_becomes_a_stop_or_pause_instruction(
    status, paper_id, paper_quote
):
    text, cited = answer_purposes(
        [PurposeRow("Example", status, paper_id=paper_id, paper_quote=paper_quote)], Tier.GENERAL
    )
    assert "check your papers or contact your care team" in text
    assert "say to stop" not in text and "say to pause" not in text
    assert cited == []


# --- the check every model phrase must pass ---


def test_even_a_plausible_rewording_uses_the_original_label_instead():
    # Vocabulary overlap does not establish the meaning of a generated explanation.
    assert checked_use(GOOD_USE + ".", GOOD_WORDS, FUROSEMIDE_PURPOSE) is None


def test_combining_uses_from_different_sentences_is_not_a_verified_quote():
    use = "is used to treat edema (swelling) from kidney disease, and high blood pressure"
    assert checked_use(use, GOOD_WORDS, FUROSEMIDE_PURPOSE) is None


def test_a_disease_type_the_label_names_is_not_counted_as_a_number():
    label = "Metformin is indicated to improve glycemic control in adults with type 2 diabetes."
    assert checked_use(label, "improve glycemic control in adults", label) == label


def test_label_words_are_matched_ignoring_case_and_punctuation():
    label = "Example is used for edema."
    assert checked_use(label, "IS USED: FOR EDEMA", label) == label


def test_whitespace_and_case_changes_return_the_complete_original_wording():
    label = "Example may relieve pain. Only for short-term use."
    assert checked_use(label.upper().replace(" ", "\n"), "may relieve pain", label) == label


@pytest.mark.parametrize(
    "use", ["Example may relieve pain.", "may relieve pain", "Example may relieve pain"]
)
def test_a_source_substring_cannot_drop_the_labels_qualification(use):
    label = "Example may relieve pain. Only for short-term use."
    assert checked_use(use, "may relieve pain", label) is None


@pytest.mark.parametrize(
    ("use", "words", "why"),
    [
        (GOOD_USE, "for the treatment of swelling caused by heart attacks", "words not in label"),
        (GOOD_USE, "edema", "a quote too short to prove anything"),
        ("is used to treat edema in 2 doses a day", GOOD_WORDS, "a number"),
        ("helps your heart get rid of extra fluid", GOOD_WORDS, "about the person"),
        ("is used to treat edema from a stroke", GOOD_WORDS, "the label never says stroke"),
        ("lowers cholesterol", GOOD_WORDS, "the label never says cholesterol"),
        ("is used to treat type 2 diabetes", GOOD_WORDS, "type 2 is not in this label"),
        ("is used for edema, so you should stop salt", GOOD_WORDS, "advice and 'you'"),
        ("is used for edema, which means it could be heart failure", GOOD_WORDS, "diagnosis"),
        ("is used to treat edema " + "and more " * 20, GOOD_WORDS, "too long"),
        ("is used to treat edema [D1]", GOOD_WORDS, "markup that fakes a source"),
        ("", GOOD_WORDS, "empty"),
    ],
)
def test_a_phrase_code_cannot_verify_is_dropped(use, words, why):
    assert checked_use(use, words, FUROSEMIDE_PURPOSE) is None, why


def test_only_known_labels_count_and_the_first_good_phrase_wins():
    label = "Example is used for edema."
    labels = {"L1": LabelFound("L1", label)}
    answer = PlainUses(
        uses=[
            PlainUse(source_id="L9", use=GOOD_USE, label_words=GOOD_WORDS),  # not a label we sent
            PlainUse(source_id="L1", use="lowers your blood pressure", label_words=GOOD_WORDS),
            PlainUse(source_id="[L1]", use=label, label_words="is used for edema"),
            PlainUse(source_id="L1", use="is used for edema", label_words=GOOD_WORDS),
        ]
    )

    assert plain_uses(answer, labels) == {"L1": label}


def test_the_model_is_sent_only_label_ids_medicine_names_and_label_text():
    message = explainer_message([(LabelFound("L1", "  Treats\nswelling. "), "furosemide")])

    assert message == "Labels:\n\n[L1] furosemide\nTreats swelling."


# --- the reply ---


def rows() -> list[PurposeRow]:
    label = LabelFound("L1", FUROSEMIDE_PURPOSE)
    return [
        PurposeRow("furosemide", "CHANGED", label=label, plain_use=GOOD_USE),
        PurposeRow("lisinopril", "CONTINUED", label=LabelFound("L2", "Lisinopril treats things.")),
        PurposeRow(
            "acetaminophen", "AS_NEEDED", paper_id="D2005", paper_quote="as needed for pain"
        ),
        PurposeRow("vitamin d", "NEW"),
        PurposeRow("amlodipine", "STOPPED", paper_id="D2006", paper_quote="amlodipine: STOPPED"),
        PurposeRow(
            "aspirin",
            "PAUSED",
            paper_id="D2007",
            paper_quote="aspirin: PAUSED",
            label=LabelFound("L3", "Aspirin text."),
        ),
    ]


def test_each_medicine_gets_one_line_from_the_best_source_it_has():
    text, cited = answer_purposes(rows(), Tier.GENERAL)

    assert text.startswith("Here is what each of your medicines is for:")
    assert f"“{label_excerpt(FUROSEMIDE_PURPOSE)}” [L1]" in text
    assert "In general," not in text
    assert "- **lisinopril**: the FDA drug label says, in its own words: “Lisinopril treats" in text
    assert "- **acetaminophen**: your papers say “as needed for pain” [D2005]" in text
    assert "- **vitamin d**: I couldn't find general information" in text
    assert "- **amlodipine**: your papers say to stop taking it. [D2006]" in text
    assert "- **aspirin**: your papers say to pause it for now. [D2007]" in text
    assert cited == ["L1", "L2", "D2005", "D2006", "D2007"]


def test_a_label_reply_says_it_cannot_know_the_patients_own_reason():
    text, _ = answer_purposes(rows(), Tier.GENERAL)

    assert "can't tell which one is yours" in text
    assert "Your care team or pharmacist can tell you" in text
    assert "your condition" not in text.casefold()


def test_without_any_label_there_is_no_label_note():
    text, _ = answer_purposes(
        [PurposeRow("acetaminophen", "AS_NEEDED", paper_id="D1", paper_quote="for pain")],
        Tier.GENERAL,
    )

    assert "FDA" not in text


def test_a_tier_2_reply_starts_with_the_care_team_line():
    text, _ = answer_purposes(rows(), Tier.CARE_TEAM)

    assert text.startswith(NO_CARE_TEAM_LINE)


def test_a_name_cannot_fake_a_source_tag_or_bold_text():
    text, _ = answer_purposes([PurposeRow("evil [D9] **name**", "STOPPED")], Tier.GENERAL)

    assert "[D9]" not in text and "**name**" not in text


# --- through the real Ask endpoint ---


class LabelsByName:
    """A fake FDA service with a different label for each medicine, and no network."""

    def __init__(self, purposes: dict[str, str]) -> None:
        self._purposes = purposes
        self.lookups: list[list[str]] = []

    def get_label(self, names: list[str]) -> LabelText:
        self.lookups.append(names)
        purpose = self._purposes.get(names[0].casefold())
        return LabelText(found=purpose is not None, medicine=names[0], purpose=purpose)


@pytest.fixture
def labels_by_name(app, llm: FakeLLM, fda):  # noqa: F811  (the shared fixture sets the rest up)
    """Like `fda`, but with a different label for each medicine."""

    def use(purposes: dict[str, str]) -> LabelsByName:
        fda(LabelText(found=False, medicine="unused"))  # model, retriever and memory overrides
        client = LabelsByName(purposes)
        app.dependency_overrides[get_tool_clients] = lambda: ToolClients(
            rxnorm=None, openfda=client
        )
        return client

    return use


PURPOSES = {
    "furosemide": FUROSEMIDE_PURPOSE,
    "metoprolol succinate er": "Metoprolol is indicated for the treatment of hypertension.",
    "potassium chloride er": "Potassium chloride is indicated for hypokalemia.",
    "lisinopril": "Lisinopril is indicated for the treatment of hypertension.",
}


@pytest.fixture
def settings(tmp_path) -> Settings:
    # The label lookup is on for these tests only; `fda` swaps in a fake FDA service.
    return make_settings(storage_dir=tmp_path / "storage", fda_label_lookup=True)


def read_purposes(llm: FakeLLM) -> None:
    """The router's reading of "What is each of my medicines for?" (ADR-0070). The agent answers
    first; this code-written reply is its fallback, so the agent's call fails here."""
    llm.queue_extraction(
        Route(route="MEDICINE", rewritten_question="q", focus_medicine=None, ask="PURPOSE")
    )
    llm.queue_reply(LLMUnavailable("down"))


def test_ask_explains_each_medicine_from_its_label_and_quotes_the_papers_first(
    client,
    confirmed_patient,
    llm: FakeLLM,
    labels_by_name,
):
    openfda = labels_by_name(PURPOSES)
    safe_gate(llm)
    read_purposes(llm)
    # Patient 1: furosemide, metoprolol, potassium chloride and lisinopril need the label (L1-L4);
    # acetaminophen's papers say "as needed for pain"; amlodipine is stopped.
    llm.queue_extraction(
        PlainUses(
            uses=[
                PlainUse(source_id="L1", use=GOOD_USE, label_words=GOOD_WORDS),
                PlainUse(source_id="L2", use="slows your heart rate", label_words=GOOD_WORDS),
            ]
        )
    )

    response = ask(client, confirmed_patient, "What is each of my medicines for?")

    body = response.json()
    assert response.status_code == 200 and body["outcome"] == "answered"
    answer = body["answer"]
    assert f"“{label_excerpt(FUROSEMIDE_PURPOSE)}” [L1]" in answer
    assert "In general," not in answer
    # L2's phrase failed the check ("your", and "heart rate" is not in its words): label words.
    assert "metoprolol succinate ER**: the FDA drug label says, in its own words" in answer
    assert "**acetaminophen**: your papers say" in answer
    stopped = re.search(
        r"\*\*amlodipine\*\*: your papers say to stop taking it\. \[(D\d+)\]", answer
    )
    assert stopped is not None
    source_id = stopped.group(1)
    assert any(c["id"] == source_id and c["kind"] == "paper" for c in body["citations"])
    evidence = next(e for e in body["evidence"] if e["id"] == source_id)
    assert evidence["page"] == 1 and "STOPPED" in evidence["text"]
    assert "can't tell which one is yours" in answer
    kinds = {c["kind"] for c in body["citations"]}
    assert kinds == {"label", "paper"}
    assert len(openfda.lookups) == 4  # one lookup per medicine without a reason in the papers
    explainer = [c for c in llm.calls if c["kind"] == "extract"][-1]
    assert explainer["schema"] is PlainUses and explainer["thinking"] is False
    assert "Labels:" in explainer["user"] and "What is each" not in explainer["user"]


def test_one_label_answering_for_two_medicines_never_gets_a_reworded_phrase(
    client,
    confirmed_patient,
    llm: FakeLLM,
    fda,  # noqa: F811  (the shared fixture)
):
    fda(LabelText(found=True, medicine="x", purpose=FUROSEMIDE_PURPOSE))  # same label for all
    safe_gate(llm)
    read_purposes(llm)

    response = ask(client, confirmed_patient, "What is each of my medicines for?")

    answer = response.json()["answer"]
    assert "In general," not in answer
    assert answer.count("the FDA drug label says, in its own words") == 4
    assert not [c for c in llm.calls if c.get("schema") is PlainUses]  # nothing to reword


def test_if_the_explainer_fails_every_medicine_shows_its_labels_own_words(
    client,
    confirmed_patient,
    llm: FakeLLM,
    labels_by_name,
):
    from app.llm import LLMUnavailable

    labels_by_name(PURPOSES)
    safe_gate(llm)
    read_purposes(llm)
    llm.queue_extraction(LLMUnavailable("down"))

    response = ask(client, confirmed_patient, "What is each of my medicines for?")

    answer = response.json()["answer"]
    assert response.json()["outcome"] == "answered"
    assert "In general," not in answer
    assert answer.count("the FDA drug label says, in its own words") == 4


def test_an_inverted_model_purpose_never_reaches_the_real_ask_response(
    client, confirmed_patient, llm: FakeLLM, labels_by_name
):
    labels_by_name({**PURPOSES, "furosemide": "Furosemide is not indicated for pain."})
    safe_gate(llm)
    read_purposes(llm)
    llm.queue_extraction(
        PlainUses(
            uses=[
                PlainUse(
                    source_id="L1",
                    use="is used to treat pain",
                    label_words="not indicated for pain",
                )
            ]
        )
    )

    body = ask(client, confirmed_patient, "What is each of my medicines for?").json()

    assert body["outcome"] == "answered"
    assert "“Furosemide is not indicated for pain.” [L1]" in body["answer"]
    assert "is used to treat pain" not in body["answer"]
    assert any(c["id"] == "L1" and c["kind"] == "label" for c in body["citations"])


@pytest.mark.parametrize("matches_original", [True, False])
def test_paused_status_requires_a_matching_original_row_through_ask(
    client, confirmed_patient, db, llm: FakeLLM, labels_by_name, matches_original
):
    items = db.exec(
        select(ProfileItem).where(
            ProfileItem.patient_id == confirmed_patient, ProfileItem.section == "medicines"
        )
    ).all()
    item = next(i for i in items if json.loads(i.data)["name_as_written"] == "amlodipine")
    item.data = json.dumps({**json.loads(item.data), "status": "PAUSED"})
    db.add(item)
    if matches_original:
        pages = db.exec(
            select(DocumentPage).where(DocumentPage.patient_id == confirmed_patient)
        ).all()
        for page in pages:
            page.text = page.text.replace("STOPPED", "PAUSED").replace(
                "STOP taking this medicine.", "Pause this medicine until reviewed."
            )
            db.add(page)
    db.commit()
    openfda = labels_by_name(PURPOSES)
    safe_gate(llm)
    read_purposes(llm)
    llm.queue_extraction(PlainUses())

    body = ask(client, confirmed_patient, "What is each of my medicines for?").json()

    assert body["outcome"] == "answered"
    if matches_original:
        match = re.search(
            r"\*\*amlodipine\*\*: your papers say to pause it for now\. \[(D\d+)\]", body["answer"]
        )
        assert match is not None
        source_id = match.group(1)
        assert any(c["id"] == source_id and c["kind"] == "paper" for c in body["citations"])
        quote = next(e for e in body["evidence"] if e["id"] == source_id)
        assert "PAUSED" in quote["text"] and quote["page"] == 1
    else:
        assert "couldn't verify this medicine's status" in body["answer"]
        assert "say to pause" not in body["answer"]
        assert not any("amlodipine" in e["text"].casefold() for e in body["evidence"])
    assert len(openfda.lookups) == 4


def test_label_lookups_stop_when_their_time_is_up(
    app, client, confirmed_patient, llm: FakeLLM, labels_by_name, settings
):
    from app.config import get_settings

    # The label lookups run outside the agent's tool limit, so a slow label service must not
    # hold the question: once the time is up, the remaining medicines go to the pharmacist.
    openfda = labels_by_name(PURPOSES)
    app.dependency_overrides[get_settings] = lambda: settings.model_copy(
        update={"label_lookup_seconds": 0.0}
    )
    safe_gate(llm)
    read_purposes(llm)

    response = ask(client, confirmed_patient, "What is each of my medicines for?")

    answer = response.json()["answer"]
    assert response.json()["outcome"] == "answered"
    assert openfda.lookups == []
    assert answer.count("I couldn't find general information") == 4
    assert "**acetaminophen**: your papers say" in answer  # the papers need no lookup
