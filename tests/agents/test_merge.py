"""Code joins the parts' checked answers (orchestrator design, items 8-12) and adds no claim."""

from dataclasses import replace

from app.agents.merge import PartResult, merge_parts
from app.agents.replies import OUT_OF_SCOPE_REPLY, SCHEDULE_REPLY, fallback_reply
from app.qa.care_lead import care_team_lead
from app.qa.excerpts import Evidence
from app.safety.messages import TIER1_MESSAGE
from app.safety.rules import Tier
from tests.summary.helpers import confirmed

PROFILE = confirmed()
LEAD = care_team_lead(PROFILE)
FALLBACK = fallback_reply(PROFILE, Tier.GENERAL)


def answered(
    reply: str, cited=(), focus=None, route="MEDICINE", evidence=(), model_written=True
) -> PartResult:
    return PartResult(
        route=route,
        outcome="answered",
        reply=reply,
        cited=list(cited),
        evidence=list(evidence),
        failed_checks=[],
        tool_names=["search_patient_document"],
        focus_medicine=focus,
        model_written=model_written,
    )


def failed(route: str = "SUMMARY") -> PartResult:
    return PartResult(
        route=route,
        outcome="fallback",
        reply=FALLBACK,
        cited=[],
        evidence=[],
        failed_checks=["UNSUPPORTED_CLAIM"],
        tool_names=[],
        focus_medicine=None,
    )


def out_of_scope() -> PartResult:
    return PartResult(
        route="OUT_OF_SCOPE",
        outcome="out_of_scope",
        reply=OUT_OF_SCOPE_REPLY,
        cited=[],
        evidence=[],
        failed_checks=[],
        tool_names=[],
        focus_medicine=None,
    )


def merge(parts, max_words: int = 45):
    return merge_parts(parts, profile=PROFILE, tier=Tier.GENERAL, max_words=max_words)


A = answered("Your discharge papers say furosemide is a water pill. [D1]", ["D1"], "furosemide")
B = answered("Your papers list a visit on June 3. [D4]", ["D4"], route="SUMMARY")


def test_two_answers_in_plan_order():
    merged = merge([A, B])

    assert merged.reply == A.reply + "\n\n" + B.reply
    assert merged.outcome == "answered"


def test_care_team_line_once_and_first():
    merged = merge(
        [
            answered(f"{LEAD}\n\nYour papers say to weigh yourself. [D4]", ["D4"]),
            answered(f"{LEAD}\n\nYour papers list a visit. [D4]", ["D4"]),
        ]
    )

    assert merged.reply.startswith(LEAD)
    assert merged.reply.count(LEAD) == 1


def test_fallback_parts_collapse_to_one_line_at_the_end():
    merged = merge([failed(), A, failed("SCHEDULE")])

    assert merged.reply == A.reply + "\n\n" + FALLBACK
    assert merged.outcome == "answered"


def test_all_fallback_is_fallback():
    merged = merge([failed(), failed("MEDICINE")])

    assert merged.reply == FALLBACK
    assert merged.outcome == "fallback"
    assert merged.cited == []


def test_all_out_of_scope_is_out_of_scope():
    merged = merge([out_of_scope(), out_of_scope()])

    assert merged.reply == OUT_OF_SCOPE_REPLY
    assert merged.outcome == "out_of_scope"


def test_fixed_lines_appear_once():
    merged = merge(
        [
            answered(f"Your papers say mornings. [D1]\n\n{SCHEDULE_REPLY}", ["D1"]),
            answered(f"Your papers say evenings. [D2]\n\n{SCHEDULE_REPLY}", ["D2"]),
        ]
    )

    assert merged.reply.count(SCHEDULE_REPLY) == 1
    assert merged.reply.endswith(SCHEDULE_REPLY)


def test_any_emergency_part_makes_the_whole_reply_911():
    emergency = replace(A, outcome="emergency", reply=TIER1_MESSAGE)

    merged = merge([B, emergency])

    assert merged.reply == TIER1_MESSAGE
    assert merged.outcome == "emergency"
    assert merged.cited == []
    assert merged.evidence == []


def test_citations_union_in_order_without_duplicates():
    first = answered("x [D1] [D4]", ["D1", "D4"], evidence=[Evidence(id="D4", page=1, text="t")])
    second = answered("y [D4] [D2]", ["D4", "D2"], evidence=[Evidence(id="D4", page=1, text="t")])

    merged = merge([first, second])

    assert merged.cited == ["D1", "D4", "D2"]
    assert [e.id for e in merged.evidence] == ["D4"]


def test_too_many_words_gives_the_safe_fallback():
    long = " ".join(["word"] * 50)

    merged = merge([answered(long), answered(long), answered(long)], max_words=45)

    assert merged.outcome == "fallback"
    assert merged.reply == FALLBACK
    assert "MERGED_TOO_LONG" in merged.failed_checks
    assert merged.cited == []


def test_focus_is_the_first_answered_part_that_names_a_medicine():
    merged = merge([failed(), B, A])

    assert merged.focus_medicine == "furosemide"


def test_a_tier2_fallback_line_does_not_repeat_the_care_team_line():
    merged = merge_parts(
        [answered(f"{LEAD}\n\nYour papers list a visit. [D4]", ["D4"]), failed()],
        profile=PROFILE,
        tier=Tier.CARE_TEAM,
        max_words=45,
    )

    assert merged.reply.startswith(LEAD)
    assert merged.reply.count(LEAD) == 1


def test_code_written_text_does_not_count_towards_the_word_limit():
    medicine_list = " ".join(["word"] * 80)  # the code-written list from the original rows

    merged = merge(
        [answered(medicine_list, route="PAPER_LIST", model_written=False), A], max_words=45
    )

    assert merged.outcome == "answered"
    assert merged.reply == medicine_list + "\n\n" + A.reply


# --- a part about several medicines, and the label note (ADR-0070) ---


def test_a_part_about_several_medicines_brings_its_own_word_limit():
    long_part = replace(answered("word " * 120), max_words=141)

    merged = merge_parts(
        [long_part, answered("Short answer. [D1]")],
        profile=PROFILE,
        tier=Tier.GENERAL,
        max_words=45,
    )

    assert merged.outcome == "answered"
    assert "MERGED_TOO_LONG" not in merged.failed_checks


def test_the_label_note_is_shown_once_and_last_and_never_counted():
    from app.agents.replies import LABEL_NOTE

    first = answered(f"In general, furosemide is used for swelling. [L1]\n\n{LABEL_NOTE}")
    second = answered(f"In general, lisinopril is used for blood pressure. [L2]\n\n{LABEL_NOTE}")

    merged = merge_parts([first, second], profile=PROFILE, tier=Tier.GENERAL, max_words=10)

    assert merged.outcome == "answered"
    assert merged.reply.count(LABEL_NOTE) == 1 and merged.reply.endswith(LABEL_NOTE)
