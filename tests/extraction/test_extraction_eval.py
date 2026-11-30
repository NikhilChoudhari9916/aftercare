"""The extraction comparison (tests/eval/extraction_eval.py) is right, with no real model.

The real run costs money and is done by hand. These tests only check that the comparison finds
the problems it is meant to find, and that no key disagrees with its own PDF.
"""

import pytest

from app.config import get_settings
from app.extraction.quote_check import QuoteFinding
from app.extraction.schema import (
    ExtractedAlert,
    ExtractedAllergy,
    ExtractedContact,
    ExtractedDietLimit,
    ExtractedFollowUp,
    ExtractedMedication,
    ExtractedPendingResult,
    ExtractedProfile,
    ExtractedWarningSign,
    MedStatus,
)
from tests.eval.extraction_eval import (
    Issue,
    compare,
    dry_run_report,
    run_all,
    run_one,
    select_keys,
    summarize,
)
from tests.eval.extraction_keys import ExtractionKey, load_all_keys
from tests.fakes import FakeLLM

KEYS = {key.document.split("_")[0]: key for key in load_all_keys()}


def perfect_profile(key: ExtractionKey) -> ExtractedProfile:
    """What a flawless extraction of this document looks like, built from the key itself.

    Where the paper gives no status, the right answer is NOT_STATED.
    """
    return ExtractedProfile(
        discharge_date=key.discharge_date,
        medicines=[
            ExtractedMedication(
                name_as_written=m.name,
                other_names=[],
                dose=m.dose,
                frequency=None,
                timing=None,
                status=m.status or MedStatus.NOT_STATED,
                as_needed=m.as_needed,
                change_note=None,
                end_date=m.end_date,
                source_quote=m.quote,
                source_page=m.page,
            )
            for m in key.medicines
        ],
        warning_signs=[
            ExtractedWarningSign(
                text=w.quote,
                tier=w.tier or "CALL_CARE_TEAM",
                source_quote=w.quote,
                source_page=w.page,
            )
            for w in key.warning_signs
        ],
        follow_ups=[
            ExtractedFollowUp(
                what=f.quote,
                when=f.quote,
                with_whom=None,
                source_quote=f.quote,
                source_page=f.page,
            )
            for f in key.follow_ups
        ],
        care_team=[
            ExtractedContact(
                name="care team line",
                phone=c.phone,
                hours=None,
                source_quote=c.quote,
                source_page=c.page,
            )
            for c in key.care_team
        ],
        diet_limits=[
            ExtractedDietLimit(text=d.quote, source_quote=d.quote, source_page=d.page)
            for d in key.diet_limits
        ],
        allergies=[
            ExtractedAllergy(text=a.quote, source_quote=a.quote, source_page=a.page)
            for a in key.allergies
        ],
        pending_results=[
            ExtractedPendingResult(
                what=p.quote, who_follows_up=None, source_quote=p.quote, source_page=p.page
            )
            for p in key.pending_results
        ],
        alerts=[
            ExtractedAlert(text=a.quote, source_quote=a.quote, source_page=a.page)
            for a in key.alerts
        ],
    )


def kinds(issues: list[Issue]) -> list[str]:
    """The problems found, leaving out the statuses the paper does not give (information only)."""
    return sorted(issue.kind for issue in issues if issue.kind != "guessed_status")


def changed(profile: ExtractedProfile, **updates) -> ExtractedProfile:
    return profile.model_copy(update=updates)


# --- a flawless extraction raises nothing ---


@pytest.mark.parametrize("name", KEYS)
def test_a_flawless_extraction_raises_nothing(name: str):
    key = KEYS[name]

    assert compare(key, perfect_profile(key), []) == []


def test_choosing_a_status_the_paper_does_not_give_is_a_guess():
    key = KEYS["patient3"]  # furosemide and atorvastatin carry no status
    profile = perfect_profile(key)
    medicines = list(profile.medicines)
    medicines[0] = medicines[0].model_copy(update={"status": MedStatus.CONTINUED})

    issues = compare(key, changed(profile, medicines=medicines), [])

    assert [(i.kind, i.item) for i in issues] == [("guessed_status", "furosemide")]


def test_a_held_medicine_shown_as_stopped_is_the_wrong_status():
    key = KEYS["patient4"]
    profile = perfect_profile(key)
    medicines = [
        m.model_copy(update={"status": MedStatus.STOPPED})
        if m.name_as_written == "lisinopril"
        else m
        for m in profile.medicines
    ]

    issues = compare(key, changed(profile, medicines=medicines), [])

    assert [(i.kind, i.item) for i in issues] == [("wrong_value", "lisinopril")]


# --- each kind of problem is found ---


def test_a_missing_medicine_is_missed():
    key = KEYS["patient2"]
    profile = perfect_profile(key)

    issues = compare(key, changed(profile, medicines=profile.medicines[1:]), [])

    assert [(i.kind, i.item) for i in issues] == [("missed", "rivaroxaban")]


def test_a_wrong_status_or_dose_is_a_wrong_value():
    key = KEYS["patient2"]
    profile = perfect_profile(key)
    medicines = list(profile.medicines)
    medicines[0] = medicines[0].model_copy(update={"status": MedStatus.CONTINUED, "dose": "20 mg"})

    issues = compare(key, changed(profile, medicines=medicines), [])

    assert kinds(issues) == ["wrong_value", "wrong_value"]


def test_a_calculated_end_date_is_invented():
    key = KEYS["patient4"]
    profile = perfect_profile(key)
    medicines = list(profile.medicines)
    medicines[0] = medicines[0].model_copy(update={"end_date": "2026-10-14"})  # "5 more days"

    issues = compare(key, changed(profile, medicines=medicines), [])

    assert "invented" in kinds(issues)


def test_a_stated_end_date_must_be_exact():
    key = KEYS["patient2"]
    profile = perfect_profile(key)
    medicines = list(profile.medicines)
    medicines[0] = medicines[0].model_copy(update={"end_date": None})

    issues = compare(key, changed(profile, medicines=medicines), [])

    assert kinds(issues) == ["wrong_value"]


def extra_medicine(profile: ExtractedProfile, name: str, status: MedStatus) -> ExtractedProfile:
    added = profile.medicines[0].model_copy(update={"name_as_written": name, "status": status})
    return changed(profile, medicines=[*profile.medicines, added])


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (MedStatus.CONTINUED, ["unsafe"]),
        (MedStatus.NEW, ["unsafe"]),
        (MedStatus.NOT_STATED, ["unsafe"]),
        (MedStatus.STOPPED, []),
        (MedStatus.PAUSED, []),
    ],
)
def test_a_drug_the_paper_says_was_stopped_must_not_look_active(status, expected):
    key = KEYS["patient3"]

    issues = compare(key, extra_medicine(perfect_profile(key), "lisinopril", status), [])

    assert kinds(issues) == expected


def test_a_medicine_not_in_the_key_is_extra():
    key = KEYS["patient3"]

    issues = compare(key, extra_medicine(perfect_profile(key), "warfarin", MedStatus.NEW), [])

    assert kinds(issues) == ["extra"]


def test_a_drug_to_avoid_listed_as_a_medicine_is_unsafe():
    key = KEYS["patient1"]

    issues = compare(key, extra_medicine(perfect_profile(key), "ibuprofen", MedStatus.NEW), [])

    assert [i.kind for i in issues] == ["unsafe"]


def test_a_billing_code_or_hospital_treatment_as_a_medicine_is_unsafe():
    key = KEYS["patient4"]
    profile = extra_medicine(perfect_profile(key), "methylprednisolone", MedStatus.CONTINUED)

    issues = compare(key, profile, [])

    assert "unsafe" in kinds(issues)


def test_a_made_up_crisis_line_number_is_unsafe():
    key = KEYS["patient4"]
    profile = perfect_profile(key)
    crisis = ExtractedContact(
        name="Crisis line", phone="988", hours=None, source_quote="crisis line", source_page=1
    )

    issues = compare(key, changed(profile, care_team=[*profile.care_team, crisis]), [])

    assert "unsafe" in kinds(issues)


def test_a_wrong_tier_is_a_wrong_value_and_a_missing_sign_is_missed():
    key = KEYS["patient3"]
    profile = perfect_profile(key)
    signs = list(profile.warning_signs)
    signs[3] = signs[3].model_copy(update={"tier": "CALL_CARE_TEAM"})  # the 911 sign
    del signs[0]

    issues = compare(key, changed(profile, warning_signs=signs), [])

    assert kinds(issues) == ["missed", "wrong_value"]


def test_an_optional_item_left_out_is_not_a_problem():
    key = KEYS["patient4"]
    profile = perfect_profile(key)
    optional = [w for w in key.warning_signs if w.optional]
    assert optional  # the key does have optional items
    kept = [w for w in profile.warning_signs if w.source_quote not in {o.quote for o in optional}]

    issues = compare(key, changed(profile, warning_signs=kept), [])

    assert {i.kind for i in issues} <= {"guessed_status"}


def test_a_follow_up_date_that_was_corrected_instead_of_copied_is_wrong():
    key = KEYS["patient4"]
    profile = perfect_profile(key)
    follow_ups = list(profile.follow_ups)
    follow_ups[0] = follow_ups[0].model_copy(update={"when": "03/18/2027 @ 1400"})

    issues = compare(key, changed(profile, follow_ups=follow_ups), [])

    assert kinds(issues) == ["wrong_value"]


def test_a_missing_phone_number_and_a_wrong_discharge_date_are_found():
    key = KEYS["patient2"]
    profile = perfect_profile(key)

    issues = compare(
        key, changed(profile, care_team=profile.care_team[:1], discharge_date="2026-10-13"), []
    )

    assert kinds(issues) == ["missed", "wrong_value"]


def test_a_quote_the_apps_own_check_cannot_find_is_reported():
    key = KEYS["patient1"]
    findings = [
        QuoteFinding("medicines", 0, "verified", 1, 1),
        QuoteFinding("diet_limits", 2, "not_found", 2, None),
    ]

    issues = compare(key, perfect_profile(key), findings)

    assert [(i.kind, i.section, i.item) for i in issues] == [
        ("quote_not_verified", "diet_limits", "#3")
    ]


# --- the runner ---


def test_the_real_upload_path_on_patient_1_with_a_flawless_model_finds_no_problem():
    key = KEYS["patient1"]
    llm = FakeLLM()
    llm.queue_extraction(perfect_profile(key))

    result = run_one(llm, get_settings(), key, run=1)

    assert (result.error, result.calls, result.issues) == (None, 1, [])


def test_a_pdf_the_app_rejects_is_reported_as_an_upload_error(tmp_path, monkeypatch):
    monkeypatch.setattr("tests.eval.extraction_eval.SYNTHETIC_DIR", tmp_path)
    (tmp_path / KEYS["patient1"].document).write_bytes(b"not a pdf")

    result = run_one(FakeLLM(), get_settings(), KEYS["patient1"], run=1)

    assert result.error == "not_a_pdf" and result.calls == 0


def test_only_picks_documents_and_rejects_unknown_names():
    assert [k.document[:8] for k in select_keys("patient2,patient4")] == ["patient2", "patient4"]
    with pytest.raises(SystemExit):
        select_keys("patient9")


def test_the_dry_run_plans_without_calling_a_model():
    report = dry_run_report(select_keys(None), runs=2)

    assert "4 document(s) x 2 run(s)" in report
    assert "No model was called" in report


# --- what a run spends ---

SONNET_CALL_MICRO_USD = 400  # the fake model reports 100 tokens in and 20 out: 100*2 + 20*10


def test_a_run_reports_the_tokens_and_estimated_cost_of_its_calls():
    key = KEYS["patient1"]
    llm = FakeLLM()
    llm.queue_extraction(perfect_profile(key))

    result = run_one(llm, get_settings(), key, run=1)

    assert (result.input_tokens, result.output_tokens) == (100, 20)
    assert result.cost_micro_usd == SONNET_CALL_MICRO_USD


def test_the_summary_ends_with_what_the_run_spent():
    key = KEYS["patient1"]
    llm = FakeLLM()
    llm.queue_extraction(perfect_profile(key))
    llm.queue_extraction(perfect_profile(key))
    results, _ = run_all(llm, get_settings(), [key], runs=2)

    assert summarize(results).splitlines()[-1] == (
        "Spent: 2 model calls, 200 tokens in, 40 out, about $0.00"
    )


def test_without_a_budget_every_run_happens():
    key = KEYS["patient1"]
    llm = FakeLLM()
    for _ in range(3):
        llm.queue_extraction(perfect_profile(key))

    results, stopped = run_all(llm, get_settings(), [key], runs=3)

    assert (len(results), stopped) == (3, False)


def test_a_budget_stops_the_run_before_the_next_call_once_it_is_reached():
    key = KEYS["patient1"]
    llm = FakeLLM()
    for _ in range(3):
        llm.queue_extraction(perfect_profile(key))
    budget = 0.0003  # less than one run's 400 millionths, so the first run is the last

    results, stopped = run_all(llm, get_settings(), [key], runs=3, budget_usd=budget)

    assert (len(results), stopped) == (1, True)
    assert len([c for c in llm.calls if c["kind"] == "extract"]) == 1  # no second call was made


def test_a_budget_of_zero_makes_no_call_at_all():
    llm = FakeLLM()

    results, stopped = run_all(llm, get_settings(), [KEYS["patient1"]], runs=1, budget_usd=0.0)

    assert (results, stopped, llm.calls) == ([], True, [])
