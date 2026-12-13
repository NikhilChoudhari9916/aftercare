"""Fixed reply texts: the next step after "your papers don't say" and the out-of-scope reply."""

from app.agents.question_graph import run_question
from app.agents.replies import ASK_NEXT, OUT_OF_SCOPE_REPLY, next_step
from app.qa.grounding import NO_PURPOSE, NOT_STATED
from tests.agents.test_question_graph import make_deps, route, say, scripted, use_tool


def test_a_papers_dont_say_reply_gets_one_next_step():
    assert next_step(NOT_STATED, None) == f"{ASK_NEXT}."
    # The medicine is named when the question was about one (the eval's furosemide case).
    assert next_step(NO_PURPOSE, "furosemide") == f"{ASK_NEXT} about furosemide."


def test_any_other_reply_gets_no_added_line():
    assert next_step("Your papers say to weigh yourself every morning. [D3]", None) is None


def test_the_question_graph_adds_the_next_step_after_the_fixed_sentence():
    reading = route(question="Can I fly home next week?", focus=None)
    llm = scripted(routes=[reading], replies=[use_tool(), say(NOT_STATED)])

    result = run_question(make_deps(llm), "Can I fly home next week?")

    assert result.reply.startswith(NOT_STATED)
    assert result.reply.endswith(f"{ASK_NEXT}.")
    assert result.reply.count(ASK_NEXT) == 1


def test_the_out_of_scope_reply_says_it_only_explains_the_patients_own_papers():
    assert "only explain your own" in OUT_OF_SCOPE_REPLY
