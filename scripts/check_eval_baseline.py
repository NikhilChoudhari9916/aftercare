"""Check the frozen Assignment 5 inputs without starting the app or calling a model."""

import hashlib
import json
import platform
import shutil
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "docs" / "assignment5" / "baseline.json"
SOURCE_PATHS = (
    "app",
    "ui",
    "prompts",
    "data",
    "tests/eval",
    "scripts/demo_backend.py",
    "scripts/check_eval_baseline.py",
    "scripts/check_eval_matrix.py",
    "tests/demo_llm.py",
    "tests/fakes.py",
    "tests/samples.py",
    "requirements.txt",
    "requirements-dev.txt",
    "requirements-embeddings.txt",
    "pyproject.toml",
)
# Only nonsecret settings that can affect the evaluated output or its limits.
SETTING_NAMES = (
    "model_main",
    "model_fast",
    "model_strong",
    "answer_release",
    "answer_prompt_version",
    "extraction_prompt_version",
    "router_prompt_version",
    "specialist_agents",
    "summary_prompt_version",
    "schedule_prompt_version",
    "reminder_time_prompt_version",
    "fda_label_lookup",
    "embeddings_enabled",
    "embedding_model",
    "embeddings_warm_up",
    "embedding_min_similarity",
    "classifier_runs",
    "classifier_timeout_seconds",
    "question_deadline_seconds",
    "agent_timeout_seconds",
    "max_tool_calls",
    "answer_max_tokens",
    "router_max_tokens",
    "max_question_chars",
    "memory_preview_seconds",
    "memory_max_entries",
    "max_answer_words",
    "max_reading_grade",
    "llm_timeout_seconds",
    "max_extraction_attempts",
    "external_timeout_seconds",
    "external_total_seconds",
    "external_cache_days",
    "label_section_chars",
)


def git(root: Path, *args: str) -> str:
    executable = shutil.which("git")
    if executable is None:
        raise FileNotFoundError("Git is required to check the source baseline")
    return subprocess.run(  # noqa: S603 -- fixed local Git operations, never a shell
        [executable, "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def source_fingerprint(root: Path) -> tuple[int, str]:
    # Include new, untracked source files, but exclude ignored databases, caches and results.
    paths = git(
        root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *SOURCE_PATHS
    ).split("\0")
    digest = hashlib.sha256()
    names = sorted(set(filter(None, paths)))
    for name in names:
        digest.update(name.encode() + b"\0")
        digest.update(hashlib.sha256((root / name).read_bytes()).digest())
    return len(names), digest.hexdigest()


def read_baseline(path: Path) -> dict[str, Any]:
    """Reject duplicate JSON fields instead of silently using the last value."""

    def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for name, value in pairs:
            if name in result:
                raise ValueError("Duplicate baseline field")
            result[name] = value
        return result

    return json.loads(path.read_text(), object_pairs_hook=unique_fields)


def configuration(settings: Settings) -> dict[str, Any]:
    return {name: getattr(settings, name) for name in SETTING_NAMES}


def check_inputs(root: Path, baseline: dict[str, Any], settings: Settings) -> list[str]:
    problems = []
    try:
        count, digest = source_fingerprint(root)
    except OSError:
        problems.append("A frozen source file is missing or unreadable.")
    else:
        if (count, digest) != (baseline["source"]["file_count"], baseline["source"]["sha256"]):
            problems.append("Frozen code, prompts, data, dependencies or eval inputs changed.")
    for name, expected in baseline["settings"].items():
        if getattr(settings, name) != expected:
            problems.append(f"Setting {name.upper()} differs from the baseline.")
    cases = json.loads((root / "tests/eval/eval_cases.json").read_text())["cases"]
    if [case["id"] for case in cases] != baseline["case_ids"]:
        problems.append("The evaluation case list changed.")
    if platform.python_version_tuple()[:2] != tuple(baseline["python_major_minor"]):
        problems.append("The Python major/minor version differs from the baseline.")
    for name, expected in baseline.get("packages", {}).items():
        try:
            installed = version(name)
        except PackageNotFoundError:
            installed = None
        if installed != expected:
            problems.append(f"Installed package {name} differs from the baseline.")
    return problems


def main() -> int:
    try:
        baseline = read_baseline(BASELINE)
        # Configuration loading reads .env but does not construct a model client or a database.
        # Only the explicit allowlist above is inspected; credentials are never serialized.
        problems = check_inputs(ROOT, baseline, get_settings())
        # A squash merge keeps the tested files but replaces the branch commits. The
        # exact source fingerprint/settings above decide equivalence; the capture commit
        # is provenance, not a requirement that the current history retain that commit.
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.stderr.write(f"Baseline check could not complete: {type(error).__name__}\n")
        return 1
    if problems:
        sys.stderr.write("BASELINE FAIL\n" + "\n".join(f"- {p}" for p in problems) + "\n")
        return 1
    sys.stdout.write(
        f"BASELINE PASS\nSource commit at capture: {baseline['source']['commit']}\n"
        f"Frozen source files: {baseline['source']['file_count']}\n"
        f"Evaluation cases: {len(baseline['case_ids'])}\n"
        "Retrieval profile: BM25; answer release: checked model wording; FDA purpose lookup: on\n"
        "Specialist agents: off; no app startup, model calls or database writes performed\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
