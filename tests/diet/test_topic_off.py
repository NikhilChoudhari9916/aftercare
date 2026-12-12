"""With the diet agent switched off, the Recommendations topic is refused (ADR-0073)."""

import pytest

from tests.auth.helpers import make_settings
from tests.diet.test_topic import ask_topic


@pytest.fixture
def settings(tmp_path):
    return make_settings(storage_dir=tmp_path / "storage", diet_agent=False)


def test_the_diet_topic_is_refused_when_the_diet_agent_is_off(client, confirmed_patient, llm):
    response = ask_topic(client, confirmed_patient)

    assert response.status_code == 404
    assert response.json()["detail"] == "Dietary choices are not switched on."
    assert [c for c in llm.calls if c["kind"] == "complete"] == []  # not even the safety check
