from ui.api_client import Me, PatientRef, UserInfo
from ui.components.shell import _initial, _links, _menu_links


def person(*roles: str, name: str = "Ada Lovelace") -> Me:
    return Me(
        user=UserInfo(id="u1", email="ada@example.com", display_name=name),
        patients=[PatientRef(id=f"p{index}", role=role) for index, role in enumerate(roles)],
    )


def test_nobody_signed_in_sees_only_the_how_it_works_link():
    assert _links(None) == [("How it works", "/#how")]


def test_a_patients_top_bar_starts_with_ask_their_home():
    # Ask is the home screen once the papers are confirmed (ADR-0068), and the Summary is folded
    # into it (ADR-0077): its full page is in the account menu.
    assert _links(person("OWNER")) == [
        ("Ask", "/"),
        ("Schedule", "/schedule"),
        ("Recommendations", "/recommendations"),
        ("Visit prep", "/visit-prep"),
        ("People", "/access"),
    ]


def test_a_patient_still_reaches_every_page_through_the_account_menu():
    assert {target for _, target in _menu_links(person("OWNER"))} == {
        "/",
        "/upload",
        "/confirm",
        "/summary",
        "/schedule",
        "/recommendations",
        "/visit-prep",
        "/access",
    }


def test_uploading_and_reviewing_papers_live_in_the_menu_not_the_top_bar():
    top_bar = {target for _, target in _links(person("OWNER"))}

    assert "/upload" not in top_bar and "/confirm" not in top_bar
    assert _menu_links(person("AIDE")) == [("Home", "/")]


def test_a_person_who_only_helps_as_an_aide_gets_just_the_home_page_in_the_menu():
    # An aide sees one schedule, reached from their home page (ADR-0060): nothing else to link to.
    assert _links(person("AIDE")) == [("Home", "/")]


def test_the_avatar_shows_the_first_letter_in_capitals():
    assert _initial(person("OWNER", name="ada lovelace")) == "A"
    assert _initial(person("OWNER", name="   ")) == "?"
