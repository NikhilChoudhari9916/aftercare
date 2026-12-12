""" "What is each of my medicines for?": papers first, then each label in plain words (ADR-0069)."""

import pytest

from app.agents.question_graph import Route
from app.config import Settings
from app.enrichment.openfda import LabelText
from app.llm import LLMUnavailable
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


# --- the check every model phrase must pass ---


def test_a_faithful_phrase_with_real_label_words_is_kept():
    assert checked_use(GOOD_USE + ".", GOOD_WORDS, FUROSEMIDE_PURPOSE) == GOOD_USE


def test_a_second_use_from_another_sentence_of_the_same_label_is_kept():
    use = "is used to treat edema (swelling) from kidney disease, and high blood pressure"
    assert checked_use(use, GOOD_WORDS, FUROSEMIDE_PURPOSE) == use


def test_a_disease_type_the_label_names_is_not_counted_as_a_number():
    label = "Metformin is indicated to improve glycemic control in adults with type 2 diabetes."
    use = "helps control blood sugar in adults with type 2 diabetes"
    assert checked_use(use, "improve glycemic control in adults", label) == use


def test_label_words_are_matched_ignoring_case_and_punctuation():
    words = "Edema: Furosemide tablets are indicated in adults"
    assert checked_use("is used for edema (swelling)", words, FUROSEMIDE_PURPOSE) is not None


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
    labels = {"L1": LabelFound("L1", FUROSEMIDE_PURPOSE)}
    answer = PlainUses(
        uses=[
            PlainUse(source_id="L9", use=GOOD_USE, label_words=GOOD_WORDS),  # not a label we sent
            PlainUse(source_id="L1", use="lowers your blood pressure", label_words=GOOD_WORDS),
            PlainUse(source_id="[L1]", use=GOOD_USE, label_words=GOOD_WORDS),
            PlainUse(source_id="L1", use="is used for edema", label_words=GOOD_WORDS),
        ]
    )

    assert plain_uses(answer, labels) == {"L1": GOOD_USE}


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
        PurposeRow("amlodipine", "STOPPED"),
        PurposeRow("aspirin", "PAUSED", label=LabelFound("L3", "Aspirin text.")),
    ]


def test_each_medicine_gets_one_line_from_the_best_source_it_has():
    text, cited = answer_purposes(rows(), Tier.GENERAL)

    assert text.startswith("Here is what each of your medicines is for:")
    assert f"- **furosemide**: In general, furosemide {GOOD_USE}. [L1]" in text
    assert "- **lisinopril**: the FDA drug label says, in its own words: “Lisinopril treats" in text
    assert "- **acetaminophen**: your papers say “as needed for pain” [D2005]" in text
    assert "- **vitamin d**: I couldn't find general information" in text
    assert "- **amlodipine**: your papers say to stop taking it." in text
    assert "- **aspirin**: your papers say to pause it for now." in text  # no label for a pause
    assert cited == ["L1", "L2", "D2005"]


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
    assert f"In general, furosemide {GOOD_USE}." in answer
    # L2's phrase failed the check ("your", and "heart rate" is not in its words): label words.
    assert "metoprolol succinate ER**: the FDA drug label says, in its own words" in answer
    assert "**acetaminophen**: your papers say" in answer
    assert "**amlodipine**: your papers say to stop taking it." in answer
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
