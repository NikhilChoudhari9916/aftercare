from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress

import pytest

from app.llm import LLMUnavailable
from tests.eval.spending import SpendingGuard
from tests.fakes import FakeLLM
from tests.safety.helpers import reply


def test_calls_are_refused_before_a_model_is_reached(tmp_path):
    fake = FakeLLM(replies=[reply("unused")])
    guard = SpendingGuard(fake, tmp_path / "ledger.json", limit=0)
    with pytest.raises(LLMUnavailable):
        guard.complete(model="claude-sonnet-5-5", system="s", messages=[], max_tokens=3000)
    assert fake.calls == [] and guard.denied == 1


def test_timeout_reservation_is_retained_across_restarts(tmp_path):
    ledger = tmp_path / "ledger.json"
    fake = FakeLLM(replies=[LLMUnavailable("timeout")])
    guard = SpendingGuard(fake, ledger)
    with pytest.raises(LLMUnavailable):
        guard.complete(model="claude-sonnet-5-5", system="s", messages=[], max_tokens=3000)
    assert guard.charged() > 0
    assert SpendingGuard(fake, ledger).charged() == guard.charged()
    assert fake.calls[0]["kind"] == "complete"


def test_unknown_model_prices_block_spending(tmp_path):
    fake = FakeLLM()
    guard = SpendingGuard(fake, tmp_path / "ledger.json")
    with pytest.raises(LLMUnavailable):
        guard.complete(model="unknown", system="s", messages=[], max_tokens=100)
    assert fake.calls == []


def test_concurrent_reservations_cannot_spend_the_same_allowance(tmp_path):
    fake = FakeLLM(replies=[LLMUnavailable("timeout") for _ in range(10)])
    guard = SpendingGuard(fake, tmp_path / "ledger.json", limit=0.07)

    def call(_):
        with suppress(LLMUnavailable):
            guard.complete(model="claude-sonnet-5-5", system="s", messages=[], max_tokens=3000)

    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(call, range(10)))
    assert guard.charged() <= 0.07
    assert guard.denied > 0


def test_actual_usage_replaces_reservation_and_is_forwarded(tmp_path):
    fake = FakeLLM(replies=[reply("done")])
    guard = SpendingGuard(fake, tmp_path / "ledger.json")
    seen = []
    guard.complete(
        model="claude-sonnet-5-5", system="s", messages=[], max_tokens=3000, on_usage=seen.append
    )
    assert len(seen) == 1 and guard.rows[0]["usage_recorded"]
    assert guard.charged() == pytest.approx(0.0004)
