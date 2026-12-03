"""Every patient endpoint, found from the app itself, refuses the wrong person (ADR-0032, ADR-0060).

The other access tests list routes by hand. This one walks the app's routes, so an endpoint added
later without a role check fails here on its own. For each route with {patient_id} in its path:
- signed out: 401,
- signed in as someone with no access to that patient: 404, so patient IDs cannot be probed,
- an aide of that patient: 403, except the routes an aide may use (AIDE_ALLOWED).
"""

import re
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.auth.helpers import FakeProvider, sign_in

AIDE_ALLOWED = {("GET", "/patients/{patient_id}/schedule")}  # ADR-0060: the schedule only
OTHER_PARAM = re.compile(r"\{(?!patient_id\})[^}]+\}")


def patient_routes() -> list[tuple[str, str]]:
    # The app's own API description lists every endpoint, however its routers are nested.
    paths = create_app().openapi()["paths"]
    return [
        (method.upper(), path)
        for path, methods in sorted(paths.items())
        if "{patient_id}" in path
        for method in sorted(methods)
    ]


ROUTES = patient_routes()


def call(client: TestClient, method: str, path: str, patient_id: str):
    url = OTHER_PARAM.sub("some-id", path.replace("{patient_id}", patient_id))
    # An empty body: the role check must refuse before the body is even read.
    return client.request(method, url, json={})


@pytest.fixture
def owner(client: TestClient, provider: FakeProvider) -> tuple[TestClient, str]:
    sign_in(client, provider, sub="owner-sub", email="owner@example.com", name="Olivia Owner")
    return client, client.get("/me").json()["patients"][0]["id"]


@pytest.fixture
def someone(
    new_client: Callable[[], TestClient], provider: FakeProvider
) -> Callable[..., TestClient]:
    def make(sub: str, email: str) -> TestClient:
        person = new_client()
        sign_in(person, provider, sub=sub, email=email, name="Someone Else")
        return person

    return make


def test_the_walk_finds_the_patient_routes():
    # Guards the walk itself: if it found nothing, every test below would pass vacuously.
    assert len(ROUTES) >= 15
    assert ("GET", "/patients/{patient_id}/schedule") in ROUTES
    assert set(ROUTES) >= AIDE_ALLOWED


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_signed_out_is_refused(new_client, owner, method, path):
    _, patient_id = owner

    assert call(new_client(), method, path, patient_id).status_code == 401


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_someone_with_no_access_gets_404(someone, owner, method, path):
    _, patient_id = owner
    stranger = someone("stranger-sub", "stranger@example.com")

    assert call(stranger, method, path, patient_id).status_code == 404


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_an_unknown_patient_id_gets_404(owner, method, path):
    client, _ = owner

    assert call(client, method, path, "no-such-patient").status_code == 404


@pytest.mark.parametrize(
    ("method", "path"), [route for route in ROUTES if route not in AIDE_ALLOWED]
)
def test_an_aide_is_refused_everywhere_but_the_schedule(someone, owner, method, path):
    client, patient_id = owner
    aide = someone("aide-sub", "aide@example.com")
    invite_id = client.post(
        f"/patients/{patient_id}/invites", json={"email": "aide@example.com"}
    ).json()["id"]
    assert aide.post(f"/invites/{invite_id}/accept").status_code == 200

    assert call(aide, method, path, patient_id).status_code == 403
