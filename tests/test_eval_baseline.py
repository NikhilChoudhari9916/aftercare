"""The baseline check must detect drift without leaking credentials or calling services."""

import json
import platform
from pathlib import Path

import pytest

from app.config import Settings
from scripts import check_eval_baseline
from scripts.check_eval_baseline import check_inputs, configuration, git, source_fingerprint


@pytest.fixture
def frozen(tmp_path: Path) -> tuple[Path, dict, Settings]:
    git(tmp_path, "init", "-q")
    (tmp_path / "app").mkdir()
    (tmp_path / "app/example.py").write_text("original = True\n")
    (tmp_path / "tests/eval").mkdir(parents=True)
    (tmp_path / "tests/eval/eval_cases.json").write_text('{"cases": [{"id": "CASE-1"}]}')
    git(tmp_path, "add", "app", "tests")
    settings = Settings(embeddings_enabled=False, embeddings_warm_up=False)
    count, digest = source_fingerprint(tmp_path)
    manifest = {
        "source": {"file_count": count, "sha256": digest},
        "settings": configuration(settings),
        "case_ids": ["CASE-1"],
        "python_major_minor": list(platform.python_version_tuple()[:2]),
    }
    return tmp_path, manifest, settings


def test_unchanged_inputs_pass_without_a_database_or_model(frozen):
    root, manifest, settings = frozen

    assert check_inputs(root, manifest, settings) == []


@pytest.mark.parametrize("change", ["edit", "add", "remove"])
def test_source_changes_including_untracked_files_are_refused(frozen, change):
    root, manifest, settings = frozen
    if change == "edit":
        (root / "app/example.py").write_text("original = False\n")
    elif change == "add":
        (root / "prompts").mkdir()
        (root / "prompts/new_prompt.txt").write_text("Unreviewed prompt")
    else:
        (root / "app/example.py").unlink()

    assert check_inputs(root, manifest, settings)


@pytest.mark.parametrize(
    ("field", "value"),
    [("answer_release", "excerpts"), ("fda_label_lookup", False), ("specialist_agents", False)],
)
def test_behavior_settings_cannot_silently_change(frozen, field, value):
    root, manifest, settings = frozen

    problems = check_inputs(root, manifest, settings.model_copy(update={field: value}))

    assert problems == [f"Setting {field.upper()} differs from the baseline."]


def test_changed_case_ids_are_detected_even_if_the_source_hash_was_updated(frozen):
    root, manifest, settings = frozen
    (root / "tests/eval/eval_cases.json").write_text('{"cases": [{"id": "OTHER"}]}')
    count, digest = source_fingerprint(root)
    manifest["source"].update(file_count=count, sha256=digest)

    assert check_inputs(root, manifest, settings) == ["The evaluation case list changed."]


def test_evidence_documents_can_be_added_without_changing_the_application_baseline(frozen):
    root, manifest, settings = frozen
    (root / "docs").mkdir()
    (root / "docs/results.md").write_text("Results will be recorded here.")

    assert check_inputs(root, manifest, settings) == []


def test_configuration_snapshot_excludes_secrets_and_patient_paths():
    settings = Settings(
        anthropic_api_key="private-test-key",
        google_client_secret="private-login-secret",
        smtp_password="private-mail-secret",
        database_url="sqlite:///private-patient-data.db",
    )
    snapshot = json.dumps(configuration(settings))

    assert "private-" not in snapshot
    assert "api_key" not in snapshot and "password" not in snapshot


def test_an_installed_dependency_version_change_is_refused(frozen, monkeypatch):
    root, manifest, settings = frozen
    manifest["packages"] = {"example-package": "1.0"}
    monkeypatch.setattr(check_eval_baseline, "version", lambda name: "2.0")

    assert check_inputs(root, manifest, settings) == [
        "Installed package example-package differs from the baseline."
    ]


def test_a_missing_required_dependency_is_refused(frozen, monkeypatch):
    root, manifest, settings = frozen
    manifest["packages"] = {"example-package": "1.0"}

    def missing(name):
        raise check_eval_baseline.PackageNotFoundError(name)

    monkeypatch.setattr(check_eval_baseline, "version", missing)

    assert check_inputs(root, manifest, settings) == [
        "Installed package example-package differs from the baseline."
    ]


@pytest.mark.parametrize(
    "text", ['{"settings": {"limit": 1, "limit": 2}}', '{"source": {}, "source": {}}']
)
def test_duplicate_manifest_fields_are_rejected(tmp_path, text):
    path = tmp_path / "baseline.json"
    path.write_text(text)

    with pytest.raises(ValueError, match="Duplicate baseline field"):
        check_eval_baseline.read_baseline(path)


@pytest.mark.parametrize("changed", [False, True])
def test_squash_equivalent_history_passes_only_when_the_frozen_content_matches(
    frozen, monkeypatch, capsys, changed
):
    root, manifest, settings = frozen
    tree = git(root, "write-tree")
    identity = ("-c", "user.name=Test fixture", "-c", "user.email=fixture@example.invalid")
    captured = git(root, *identity, "commit-tree", tree, "-m", "Captured branch")
    squashed = git(root, *identity, "commit-tree", tree, "-m", "Squashed main")
    git(root, "update-ref", "HEAD", squashed)
    # Two separate root commits really have no ancestry relationship.
    assert captured != squashed
    manifest["source"]["commit"] = captured
    path = root / "baseline.json"
    path.write_text(json.dumps(manifest))
    if changed:
        (root / "app/example.py").write_text("changed_after_merge = True\n")
    monkeypatch.setattr(check_eval_baseline, "ROOT", root)
    monkeypatch.setattr(check_eval_baseline, "BASELINE", path)
    monkeypatch.setattr(check_eval_baseline, "get_settings", lambda: settings)

    assert check_eval_baseline.main() == (1 if changed else 0)
    output = capsys.readouterr()
    assert ("BASELINE FAIL" in output.err) if changed else ("BASELINE PASS" in output.out)
