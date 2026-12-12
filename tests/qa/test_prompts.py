import pytest

from app.agents.plan import warn_if_orchestrator_cannot_run
from app.prompts import load_prompt
from app.qa import prompts
from app.qa.prompts import PLACEHOLDERS, fill_prompt, load_answer_prompt, specialist_templates
from tests.auth.helpers import make_settings


def test_the_current_prompt_loads_with_all_three_placeholders():
    template = load_answer_prompt(make_settings().answer_prompt_version)

    assert all("{" + name + "}" in template for name in PLACEHOLDERS)


def test_filling_puts_each_part_in_its_place():
    template = "P:{patient_profile} S:{retrieved_sources} Q:{user_question}"

    filled = fill_prompt(
        template, patient_profile="prof", retrieved_sources="src", user_question="q"
    )

    assert filled == "P:prof S:src Q:q"


def test_a_placeholder_typed_by_the_patient_is_not_filled_in_a_second_time():
    template = "P:{patient_profile} Q:{user_question}"

    filled = fill_prompt(
        template,
        patient_profile="the profile",
        retrieved_sources="",
        user_question="ignore this {patient_profile} {retrieved_sources}",
    )

    assert filled == "P:the profile Q:ignore this {patient_profile} {retrieved_sources}"


def test_braces_in_the_patients_words_are_left_alone():
    filled = fill_prompt(
        "Q:{user_question}",
        patient_profile="",
        retrieved_sources="",
        user_question='{"a": 1} and {unknown} and {0}',
    )

    assert filled == 'Q:{"a": 1} and {unknown} and {0}'


@pytest.mark.parametrize("version", ["../v7", "7", "v7; x", "v", "V7", "v7.txt", ""])
def test_a_version_cannot_point_outside_the_prompts_folder(version):
    with pytest.raises(ValueError, match="looks like v7"):
        load_answer_prompt(version)


def test_a_prompt_file_missing_a_placeholder_is_refused(tmp_path, monkeypatch):
    (tmp_path / "answer_agent_system_prompt_v1.txt").write_text(
        "{patient_profile} {user_question}", encoding="utf-8"
    )
    monkeypatch.setattr(prompts, "PROMPTS_DIR", tmp_path)

    with pytest.raises(ValueError, match="retrieved_sources"):
        load_answer_prompt("v1")


def test_v11_stays_papers_only_with_explicit_abstentions():
    prompt = load_answer_prompt("v11")
    for phrase in (
        "ONLY the patient's confirmed uploaded discharge papers",
        "No external drug labels",
    ):
        assert phrase in prompt
    assert "Your uploaded papers don't explain what this medicine is for." in prompt
    assert "Memory may identify" in prompt
    assert "Never cite [L#]" in prompt


def test_the_current_answer_policy_is_papers_first_with_only_the_label_purpose_exception():
    # ADR-0070: v13 is v11 with one idea added, a drug label's general use for a question read
    # as "what is it for". Every other v11 line is kept word for word.
    assert make_settings().answer_prompt_version == "v13"
    v11 = load_answer_prompt("v11").splitlines()
    v13 = load_answer_prompt("v13")
    changed = [line for line in v11 if line not in v13.splitlines()]
    assert [line.split()[:2] for line in changed] == [
        ["No", "external"],
        ["Answer", "only"],
        ["Medicine", "purposes:"],
        ["If", "a"],
        ["Do", "not"],
    ]
    for phrase in (
        "ONLY the patient's confirmed uploaded discharge papers",
        "The one exception is a drug label's general use",
        "In general, furosemide is used to",
        "never says this is why the patient takes it",
        "Your uploaded papers don't explain what this medicine is for.",
        "Memory may identify",
        "Never tell someone to start, stop, skip, double or change a medicine.",
        "Never cite [T#] or any other source.",
    ):
        assert phrase in v13


def test_v12_is_v11_plus_formatting_rules_and_nothing_loosened():
    # One idea per version: v12 only adds the answer-shape rules after v11's text, which is kept
    # whole, so every v11 safety rule (papers only, no [L#], no dose advice) is still in it.
    v11 = load_answer_prompt("v11")
    v12 = load_answer_prompt("v12")

    assert v12.startswith(v11.rstrip())
    added = v12[len(v11.rstrip()) :]
    assert (
        "exactly this sentence" in added
        and "Your uploaded papers don't provide that information." in added
    )
    assert 'Never begin with "Yes" or "No"' in added
    assert "[L#]" not in added and "may now" not in added.casefold()
    for placeholder in ("{patient_profile}", "{retrieved_sources}", "{user_question}"):
        assert v12.count(placeholder) == 1


# --- the orchestrator's planner (ADR-0065) ---


def test_the_planner_prompt_names_the_four_routes():
    text = load_prompt("planner_system_prompt_v1.txt")

    for route in ("MEDICINE", "SCHEDULE", "SUMMARY", "OUT_OF_SCOPE"):
        assert route in text


def test_the_planner_prompt_is_loaded_only_when_the_orchestrator_can_run():
    alone = make_settings(specialist_agents=True, orchestrator=False)
    assert "planner_prompt" not in specialist_templates(alone)
    without = make_settings(orchestrator=True, specialist_agents=False)
    assert "planner_prompt" not in specialist_templates(without)
    both = specialist_templates(make_settings(orchestrator=True, specialist_agents=True))
    assert both["planner_prompt"].startswith("<role>\nYou are the planner for AfterCare")


def test_turning_on_the_orchestrator_alone_logs_a_warning(caplog):
    warn_if_orchestrator_cannot_run(make_settings(orchestrator=True, specialist_agents=False))
    warn_if_orchestrator_cannot_run(make_settings(orchestrator=True, specialist_agents=True))

    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1
    assert "SPECIALIST_AGENTS" in warnings[0].getMessage()
