"""The load test runs only against the scripted demo backend, never a backend with a real model."""

import httpx
import pytest

from scripts.load_test import DEFAULT_BASE_URL, prepare


def client_for(paths: dict[str, int]) -> httpx.Client:
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(paths.get(request.url.path, 404), json={})

    client = httpx.Client(base_url="http://127.0.0.1:8010", transport=httpx.MockTransport(answer))
    client.seen = seen  # type: ignore[attr-defined]
    return client


def test_it_refuses_a_backend_that_is_not_the_demo_and_signs_nothing_in():
    client = client_for({"/auth/dev-login": 303})

    with pytest.raises(SystemExit):
        prepare(client)

    assert "/auth/dev-login" not in client.seen  # type: ignore[attr-defined]


def test_the_default_address_is_not_the_real_backends_port():
    assert ":8000" not in DEFAULT_BASE_URL
