from app.llm import LLMResponse
from app.qa.grounding import GroundingVerdict
from tests.eval.diagnostics import DiagnosticLLM
from tests.fakes import FakeLLM


def test_only_visible_rejected_drafts_and_structured_support_are_retained():
    raw = (
        "<analysis>hidden test reasoning</analysis>Visible fact. [D1]"
        "<followups>- hidden button</followups>"
    )
    inner = FakeLLM(
        replies=[LLMResponse(text=raw, tool_calls=[], stop_reason="end_turn", content=[])]
    )
    trace = DiagnosticLLM(inner)
    trace.complete(model="test", system="test", messages=[], tools=[{}])
    assert trace.events == [{"kind": "draft", "visible": "Visible fact. [D1]"}]
    trace.extract(
        model="test",
        system="test",
        user='{"claims": [], "paper_passages": {}}',
        schema=GroundingVerdict,
    )
    assert trace.events[1]["verdict"] == {"claims": []}
    assert "hidden" not in str(trace.events)
