from app.tools import default_registry


def run(name, context, arguments):
    return default_registry().run(name, arguments, context)


def test_a_confirmed_medicine_gets_its_label_purpose_and_warnings(
    confirmed_patient, context_for, outside
):
    result = run("search_fda_label", context_for(confirmed_patient), {"medicine": "furosemide"})

    assert result["ok"]
    assert result["data"]["purpose"] == "Treats swelling."
    assert result["data"]["warnings"] == "Can cause low potassium."
    assert "400 mg" not in str(result)  # dosage is never passed on


def test_a_brand_name_from_the_papers_works_too(confirmed_patient, context_for):
    result = run("search_fda_label", context_for(confirmed_patient), {"medicine": "lasix"})

    assert result["ok"]


def test_a_medicine_that_is_not_in_the_papers_is_refused_without_asking_the_service(
    confirmed_patient, context_for, outside
):
    result = run("search_fda_label", context_for(confirmed_patient), {"medicine": "ibuprofen"})

    assert result == {"ok": False, "error": "That is not one of the patient's confirmed medicines."}
    assert outside.requests == []


def test_a_label_lookup_that_cannot_reach_the_service_says_so(
    confirmed_patient, context_for, outside
):
    outside.down = True

    result = run("search_fda_label", context_for(confirmed_patient), {"medicine": "furosemide"})

    assert result["ok"] is False
    assert "not reachable" in result["error"]


def test_a_label_lookup_without_the_service_set_up_says_so(confirmed_patient, context_for):
    context = context_for(confirmed_patient, openfda=None)

    assert not run("search_fda_label", context, {"medicine": "furosemide"})["ok"]


def test_rxnorm_gives_the_ids_and_names(confirmed_patient, context_for):
    result = run("lookup_rxnorm", context_for(confirmed_patient), {"name": "furosemide"})

    assert result["ok"]
    assert result["data"]["rxcui"] == "4603"
    assert result["data"]["ingredient"] == "furosemide"


def test_rxnorm_cannot_reach_the_service_or_is_not_set_up(confirmed_patient, context_for, outside):
    outside.down = True
    down = run("lookup_rxnorm", context_for(confirmed_patient), {"name": "furosemide"})
    assert not down["ok"]
    assert "not reachable" in down["error"]

    missing = context_for(confirmed_patient, rxnorm=None)
    assert not run("lookup_rxnorm", missing, {"name": "furosemide"})["ok"]


def test_rxnorm_refuses_a_name_that_is_not_a_confirmed_medicine_without_asking_the_service(
    confirmed_patient, context_for, outside
):
    context = context_for(confirmed_patient)

    for name in ("ibuprofen", "my address is 12 Elm Street"):
        result = run("lookup_rxnorm", context, {"name": name})
        assert result == {
            "ok": False,
            "error": "That is not one of the patient's confirmed medicines.",
        }

    assert outside.requests == []


def test_rxnorm_accepts_the_papers_other_names_in_any_case(confirmed_patient, context_for):
    context = context_for(confirmed_patient)

    assert run("lookup_rxnorm", context, {"name": "  LASIX "})["ok"]
    assert run("lookup_rxnorm", context, {"name": "Furosemide"})["ok"]


def test_rxnorm_only_takes_a_short_name(confirmed_patient, context_for, outside):
    context = context_for(confirmed_patient)

    assert not run("lookup_rxnorm", context, {"name": "x" * 81})["ok"]
    assert outside.requests == []


# --- read_label_purposes (ADR-0070): several medicines' general uses in one call ---


def test_each_confirmed_medicine_gets_only_its_labels_purpose(
    confirmed_patient, context_for, outside
):
    result = run(
        "read_label_purposes",
        context_for(confirmed_patient),
        {"medicines": ["furosemide", "Zestril"]},
    )

    assert result["ok"]
    labels = result["data"]["labels"]
    assert [(item["medicine"], item["found"]) for item in labels] == [
        ("furosemide", True),
        ("lisinopril", True),  # the brand name led to the profile's own name
    ]
    assert all(item["purpose"] == "Treats swelling." for item in labels)
    assert "potassium" not in str(result)  # warnings are not part of a purpose answer
    assert "400 mg" not in str(result)  # dosage is never passed on


def test_a_name_that_is_not_the_patients_is_not_looked_up_or_repeated(
    confirmed_patient, context_for, outside
):
    result = run(
        "read_label_purposes",
        context_for(confirmed_patient),
        {"medicines": ["ibuprofen for my headache"]},
    )

    assert result["ok"]
    (item,) = result["data"]["labels"]
    assert item["found"] is False and item["medicine"] == ""
    assert "headache" not in str(result)  # the model's words are never sent back
    assert outside.requests == []


def test_the_same_medicine_asked_twice_is_looked_up_once(confirmed_patient, context_for, outside):
    result = run(
        "read_label_purposes",
        context_for(confirmed_patient),
        {"medicines": ["furosemide", "LASIX"]},
    )

    assert len(result["data"]["labels"]) == 1


def test_label_lookups_stop_when_their_time_is_up(confirmed_patient, context_for, outside):
    context = context_for(confirmed_patient, label_lookup_seconds=0.0)

    result = run("read_label_purposes", context, {"medicines": ["furosemide"]})

    (item,) = result["data"]["labels"]
    assert item["found"] is False and "no time" in item["note"]
    assert outside.requests == []


def test_a_label_service_that_is_down_is_reported_per_medicine(
    confirmed_patient, context_for, outside
):
    outside.down = True

    result = run(
        "read_label_purposes", context_for(confirmed_patient), {"medicines": ["furosemide"]}
    )

    assert result["ok"]
    assert result["data"]["labels"][0]["found"] is False


def test_the_label_purposes_tool_needs_the_label_service(confirmed_patient, context_for):
    context = context_for(confirmed_patient, openfda=None)

    assert not run("read_label_purposes", context, {"medicines": ["furosemide"]})["ok"]


def test_the_label_purposes_tool_takes_a_short_list_only(confirmed_patient, context_for):
    context = context_for(confirmed_patient)

    assert not run("read_label_purposes", context, {"medicines": []})["ok"]
    assert not run("read_label_purposes", context, {"medicines": ["x"] * 13})["ok"]
