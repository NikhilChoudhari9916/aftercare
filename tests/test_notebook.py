"""The final notebook still runs from top to bottom and still shows what it says it shows."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

NOTEBOOK = Path(__file__).resolve().parent.parent / "notebooks" / "aftercare_final.ipynb"

# Runs each code cell in one namespace, as a kernel would. A separate process, because the
# notebook sets its own environment and database before importing the app.
RUNNER = """
import json, sys
cells = json.load(open(sys.argv[1]))["cells"]
namespace = {"__name__": "__main__"}
for cell in cells:
    if cell["cell_type"] == "code":
        exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
"""


def test_the_notebook_runs_and_its_checks_hold():
    result = subprocess.run(  # noqa: S603  (our own interpreter and our own notebook)
        [sys.executable, "-c", RUNNER, str(NOTEBOOK)],
        cwd=NOTEBOOK.parent,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )

    assert result.returncode == 0, result.stderr[-3000:]
    for line in (
        "Models: scripted (no API key)",
        "Quote check: {'verified': 11}",
        "Stopped or as-needed medicine in the file: False",
        "Exactly the fixed 911 text: True",
        "Calendar file: 200",
        "Sam reading Alex's schedule: 404",
        "Patient words in the trace: False",
        "Busy: 503",
        "Emergency while full: 200 True",
        "[picture: How one question flows through AfterCare]",
        "[picture: The two-part question, step by step]",
        "MEDICINE  agent tools: ",
        "[picture: AfterCare end to end]",
        "[picture: The frontend: screens, one API client, the backend]",
        "Any UI file imports the backend package: False",
        "Emergency recall by the rules alone: 4/4",
        "Non-emergency questions sent to 911: 0/34",
        "Right passage in the top 4",
        "Requests made by this notebook",
        "Core evaluation: 38 questions, revision 19, one run each",
        "35/38 (92.11%)",
        "Question reading accuracy (recorded)",
        "Load study (recorded, scripted models)",
        "[picture: Recorded real-model results]",
    ):
        assert line in result.stdout, line


def test_the_saved_notebook_uses_the_free_scripted_models():
    cells = json.loads(NOTEBOOK.read_text())["cells"]
    setup = "".join(next(c for c in cells if c["cell_type"] == "code")["source"])

    assert "Models: scripted (no API key)" in setup
    assert "RUN_PAID_EVAL" not in NOTEBOOK.read_text()  # one mode: no paid switch
    assert "sk-ant" not in NOTEBOOK.read_text()  # no key is ever saved in the file


def test_the_pinned_commit_exists():
    """Colab checks out this exact commit; a wrong ID stops the notebook at its first cell."""
    setup = "".join(
        next(c for c in json.loads(NOTEBOOK.read_text())["cells"] if c["cell_type"] == "code")[
            "source"
        ]
    )
    pinned = re.search(r'PINNED_COMMIT = \(?\s*"([0-9a-f]{40})"', setup)
    assert pinned, "PINNED_COMMIT must be a full 40-character commit ID"
    shallow = subprocess.run(  # noqa: S603 (fixed git command)
        ["git", "rev-parse", "--is-shallow-repository"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    if shallow.stdout.strip() != "false":
        pytest.skip("a shallow clone (as in CI) does not hold older commits")
    commit = f"{pinned.group(1)}^{{commit}}"
    found = subprocess.run(  # noqa: S603 (fixed git command)
        ["git", "cat-file", "-e", commit],  # noqa: S607
        capture_output=True,
        check=False,
    )
    assert found.returncode == 0, f"{pinned.group(1)} is not a commit in this repository"
