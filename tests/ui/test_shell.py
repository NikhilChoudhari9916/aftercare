from ui.api_client import Me, PatientRef, UserInfo
from ui.components.shell import _initial, _links


def person(*roles: str, name: str = "Ada Lovelace") -> Me:
    return Me(
        user=UserInfo(id="u1", email="ada@example.com", display_name=name),
        patients=[PatientRef(id=f"p{index}", role=role) for index, role in enumerate(roles)],
    )


def test_nobody_signed_in_sees_only_the_how_it_works_link():
    assert _links(None) == [("How it works", "#how")]


def test_a_patient_gets_every_page():
    assert [text for text, _ in _links(person("OWNER"))] == [
        "Home",
        "Upload",
        "Review",
        "My data",
        "Summary",
        "Schedule",
        "Recommendations",
        "Ask",
        "Visit prep",
        "People",
    ]
    assert [target for _, target in _links(person("OWNER"))] == [
        "/",
        "/upload",
        "/confirm",
        "/my-data",
        "/summary",
        "/schedule",
        "/recommendations",
        "/ask",
        "/visit-prep",
        "/access",
    ]


def test_a_person_who_only_helps_as_an_aide_gets_just_the_home_page_in_the_menu():
    # An aide sees one schedule, reached from their home page (ADR-0060): nothing else to link to.
    assert _links(person("AIDE")) == [("Home", "/")]


def test_the_avatar_shows_the_first_letter_in_capitals():
    assert _initial(person("OWNER", name="ada lovelace")) == "A"
    assert _initial(person("OWNER", name="   ")) == "?"
