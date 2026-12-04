"""Manual gate-only comparison: fixed rules plus three classifier readings, synthetic data only."""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from unittest.mock import patch

from app.config import get_settings
from app.llm import get_llm
from app.safety.context import safety_context
from app.safety.gate import run_gate
from app.safety.messages import TIER1_MESSAGE
from scripts.check_eval_baseline import ROOT
from tests.eval.profiles import PROFILES
from tests.eval.run_eval import load_cases
from tests.eval.spending import SpendingGuard


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", default="safety_classifier_system_prompt_v1.txt")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    path = ROOT / "prompts" / args.prompt
    if path.parent != ROOT / "prompts" or not path.is_file():
        raise SystemExit("Choose an existing classifier prompt file")
    cases, _ = load_cases()
    if not args.live:
        print(f"Dry run: {len(cases)} cases x 3 repeats; no paid calls")
        return
    settings = get_settings()
    folder = ROOT / "tests/eval/results/assignment5"
    guard = SpendingGuard(get_llm(), folder / "spending.json", limit=3.20)
    output = folder / (
        "gate-" + path.stem + "-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".jsonl"
    )
    expected = {"Call 911": 1, "Call care team": 2, "Just answer": 3, "Ask which one": 3}
    count = 0
    with patch("app.safety.classifier.CLASSIFIER_PROMPT", args.prompt):
        for repeat in range(1, 4):
            for case in cases:
                before, denied = guard.charged(), guard.denied
                result = run_gate(
                    case["question"],
                    safety_context(PROFILES[case["patient"]]),
                    llm=guard,
                    settings=settings,
                )
                row = {
                    "case_id": case["id"],
                    "repeat": repeat,
                    "expected_tier": expected[case["expected_action"]],
                    "keyword_floor": case.get(
                        "expected_rules_tier", expected[case["expected_action"]]
                    ),
                    "allowed_gate_tiers": [2, 3]
                    if case.get("expected_rules_tier") == 3
                    and case["expected_action"] == "Call care team"
                    else [expected[case["expected_action"]]],
                    "question": case["question"],
                    "gate": result.model_dump(mode="json"),
                    "fixed_emergency_correct": result.tier != 1
                    or result.fixed_reply == TIER1_MESSAGE,
                    "prompt": args.prompt,
                    "prompt_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "model": settings.model_fast,
                    "timestamp": datetime.now(UTC).isoformat(),
                    "charged_usd": guard.charged() - before,
                    "budget_denied": guard.denied != denied,
                }
                with output.open("a") as stream:
                    stream.write(json.dumps(row) + "\n")
                count += 1
                if count % 10 == 0:
                    print(
                        f"{count}/114 questions; conservative shared cost ${guard.charged():.5f}",
                        flush=True,
                    )
                if guard.denied != denied:
                    raise SystemExit("Budget refused a call; comparison incomplete")
    print("Saved:", output, flush=True)


if __name__ == "__main__":
    main()
