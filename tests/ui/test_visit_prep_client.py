import asyncio
import json

import httpx
import pytest

from ui.api_client import BackendClient, Rejected

TOKEN = "t" * 43


def test_memory_client_forwards_confirmation_exactly_and_never_puts_text_in_urls():
    seen = []
    body = {"text": "My synthetic report", "preview_token": "signed-review"}
    row = {
        "id": "entry",
        "profile_version_id": "v",
        "kind": "SYMPTOM",
        "occurred_at": "2026-01-01T10:00:00Z",
        "text": body["text"],
        "medicine_item_id": None,
        "medicine_name": None,
        "dose_status": None,
        "safety_tier": 3,
        "confirmed_at": "2026-01-01T10:00:00Z",
        "updated_at": "2026-01-01T10:00:00Z",
        "provenance": "patient_report",
    }

    def handler(request):
        seen.append(request)
        return httpx.Response(201, json=row)

    client = BackendClient("http://backend.test", transport=httpx.MockTransport(handler))
    result = asyncio.run(client.save_memory(TOKEN, "p", "symptoms", body))
    assert result.text == body["text"]
    assert json.loads(seen[0].content) == body
    assert seen[0].headers["cookie"] == "aftercare_session=" + TOKEN
    assert str(seen[0].url) == "http://backend.test/patients/p/symptoms"


@pytest.mark.parametrize("status", [403, 409, 422])
def test_memory_rejections_are_plain_language(status):
    client = BackendClient(
        "http://backend.test",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                status, json={"detail": "Please review this entry again."}
            )
        ),
    )
    with pytest.raises(Rejected, match="Please review"):
        asyncio.run(client.preview_memory(TOKEN, "p", {}))


def test_forget_requires_the_confirm_parameter_and_scoped_patient_path():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(204)

    client = BackendClient("http://backend.test", transport=httpx.MockTransport(handler))
    asyncio.run(client.delete_memory(TOKEN, "patient-a", "entry-1"))
    assert str(seen[0].url) == "http://backend.test/patients/patient-a/memory/entry-1?confirm=true"
