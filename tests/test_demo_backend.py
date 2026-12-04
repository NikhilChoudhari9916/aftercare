from app.documents.deps import get_llm_or_503
from tests.demo_llm import DemoLLM
from tests.documents.test_upload_api import decide_all, owner, upload
from tests.samples import patient1_profile


def test_demo_upload_and_typed_reminder_do_not_confuse_output_schemas(client, provider, app):
    demo = DemoLLM()
    demo.queue_extraction(patient1_profile())
    app.dependency_overrides[get_llm_or_503] = lambda: demo
    patient = owner(client, provider)
    assert upload(client, patient).status_code == 202
    draft = client.get(f"/patients/{patient}/extraction").json()
    assert client.put(f"/patients/{patient}/profile", json=decide_all(draft)).status_code == 200
    result = client.post(
        f"/patients/{patient}/reminder-time", json={"slot": "MORNING", "text": "7:30"}
    )
    assert (result.status_code, result.json()) == (200, {"time": None})
    assert len(demo.calls) == 1


def test_real_backend_without_a_key_returns_service_unavailable_not_server_error(
    client, provider, app, monkeypatch
):
    import app.documents.deps as deps
    from app.llm import LLMUnavailable

    def unavailable():
        raise LLMUnavailable("not configured")

    monkeypatch.setattr(deps, "get_llm", unavailable)
    patient = owner(client, provider)
    app.dependency_overrides.pop(get_llm_or_503, None)
    result = client.post(
        f"/patients/{patient}/reminder-time", json={"slot": "MORNING", "text": "7:30"}
    )
    assert result.status_code == 503
